from datetime import datetime, timezone
from app.extensions import db
from app.communications.models import NotificationLog, TruckIssue, utcnow
from app.communications.providers.sms_provider import send_sms
from app.communications.providers.mail_provider import send_email
import app.audit.service as audit_service
from app.audit import actions
def _log_notification(
        recipient: str,
        channel: str,
        message: str,
        status: str,
        trip_id: int=None,
        provider: str=None, 
        error: str=None,
    ): 

    """
     Internal helper to write notification logs with provider and error details. 
     This is to allow clear operational diagnostics in case of external dependency failures.
    """

    log = NotificationLog(
        trip_id=trip_id,
        recipient=recipient,
        channel=channel,
        message=message,
        provider=provider,
        error=error,
        status=status,
        sent_at=utcnow(),
    )
    db.session.add(log)
    db.session.commit()
    return log

def send_onboarding_sms(
    phone:str,
    temp_password:str
) -> bool:
    """called by auth.service.onboard_driver(). True if the provider accepted the message"""
    message=f"Welcome to Routify. Your temp password is: {temp_password}"
    error_detail = None
    try:
        send_sms(phone, message)
        sent = True 
    except Exception as e:
        sent = False
        error_detail = f"{type(e).__name__}: {str(e)[:150]}"  # Capture the exception type and first 150 characters of the message

    #Security : Never log the real text: it contains the temp password
    _log_notification(
        recipient=phone,
        channel="sms",
        message="Onboarding SMS",
        status="sent" if sent else "failed",
        provider="africas_talking",
        error=error_detail,
    )
    return sent

def send_manager_invite_email(
    user,
    invite_link:str
) -> bool:
    """called by auth.service.onboard_manager(). True if the provider accepted the message"""
    subject = "You've been invited to Routify"
    body = f"Hello {user.name},\n\nYou have been invited to join Routify as a manager. Please use the following link to set up your account:\n\n{invite_link}\n\nBest regards,\nThe Routify Team"
    error_detail = None
    try:
        send_email(user.email, subject, body)
        sent = True 
    except Exception as e:
        sent = False
        error_detail = f"{type(e).__name__}: {str(e)[:150]}"  # Capture the exception type and first 150 characters of the message

    _log_notification(
        recipient=user.email,
        channel="email",
        message="Manager Invitation Email",
        status="sent" if sent else "failed",
        provider="flask_mail",
        error=error_detail,
    )
    return sent

def send_password_reset_sms(phone:str, temp_password:str) -> bool:
    """called by auth.service.reset_password(). True if the provider accepted the message"""
    message=f"Your Routify password has been reset. Your new temp password is: {temp_password}"
    error_detail = None
    try:
        send_sms(phone, message)
        sent = True 
    except Exception as e:
        sent = False
        error_detail = f"{type(e).__name__}: {str(e)[:150]}"  # Capture the exception type and first 150 characters of the message

    #Security : Never log the real text: it contains the temp password
    _log_notification(
        recipient=phone,
        channel="sms",
        message="Password Reset SMS",
        status="sent" if sent else "failed",
        provider="africas_talking",
        error=error_detail,
    )
    return sent


def notify_trip_started(trip, manager_phone:str) -> None:
    """called by trips.service.start_trip()"""
    message = f"Trip #{trip.id} started (truck #{trip.truck.id}, driver #{trip.driver.id})."
    try:
        send_sms(manager_phone, message)
        _log_notification(manager_phone, "sms", message, "sent", trip_id=trip.id, provider="africas_talking")
    except Exception as e:
        error_detail = f"{type(e).__name__}: {str(e)[:150]}"
        _log_notification(manager_phone, "sms", message, "failed", trip_id=trip.id, provider="africas_talking",error=error_detail)


def notify_trip_ended(trip, manager_phone:str) -> None:
    """called by trips.service.end_trip"""
    message = f"Trip #{trip.id} ended (truck #{trip.truck.id}, driver #{trip.driver.id})."

    try:
        send_sms(manager_phone, message)
        _log_notification(manager_phone, "sms", message, "sent", trip_id=trip.id, provider="africas_talking")
    except Exception as e:
        error_detail = f"{type(e).__name__}: {str(e)[:150]}"
        _log_notification(manager_phone, "sms", message, "failed", trip_id=trip.id, provider="africas_talking",error=error_detail)


def notify_manager_documents_pending(
    driver_id:int,
    manager_phone:str
) -> None:
    """Called by documents.service.upload_document()"""
    message = f"Driver #{driver_id} has submitted pending documents for review."

    try:
        send_sms(manager_phone, message)
        _log_notification(manager_phone, "sms", message, "sent", provider="africas_talking")
    except Exception as e:
        error_detail = f"{type(e).__name__}: {str(e)[:150]}"
        _log_notification(manager_phone, "sms", message, "failed", provider="africas_talking", error=error_detail)

def report_issue(
    truck_id:int,
    driver_id:int,
    issue_type: str,
    description:str,
    manager_phone:str
) -> TruckIssue:
    """Creates the TruckIssue first — the record persists even if the SMS fails."""
    issue = TruckIssue(
        truck_id=truck_id,
        driver_id=driver_id,
        issue_type=issue_type,
        description=description,
        status="open",
        reported_at=utcnow(),
    )
    db.session.add(issue)
    db.session.commit()

    audit_service.record(
        actor_id=driver_id,
        action=actions.ISSUE_REPORT,
        entity_type="TruckIssue",
        entity_id=issue.id,
        outcome="success",
    )

    message = f"Truck #{truck_id} issue reported ({issue_type}): {description}"
    try:
        send_sms(manager_phone, message)
        _log_notification(manager_phone, "sms", message, "sent", provider="africas_talking")
    except Exception as e:
        error_detail = f"{type(e).__name__}: {str(e)[:150]}"
        _log_notification(manager_phone, "sms", message, "failed", provider="africas_talking", error=error_detail)

    return issue

def resolve_issue(issue_id:int, requesting_manager_id:int) -> TruckIssue:
    issue = db.session.get(TruckIssue, issue_id) or TruckIssue.query.get_or_404(issue_id)
    issue.status = "resolved"
    issue.resolved_at = utcnow()
    db.session.commit()

    audit_service.record(
        actor_id=requesting_manager_id,
        action=actions.ISSUE_RESOLVE,
        entity_type="TruckIssue",
        entity_id=issue.id,
        outcome="success",
    )

    return issue

def list_issues(
    status: str=None,
    truck_id:int=None
):
    query = TruckIssue.query

    if status is not None:
        query = query.filter_by(status=status)

    if truck_id is not None:
        query = query.filter_by(truck_id=truck_id)

    return query.order_by(TruckIssue.reported_at.desc()).all()

def list_notification_logs():
    return NotificationLog.query.order_by(NotificationLog.sent_at.desc()).all()