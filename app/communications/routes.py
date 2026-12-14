from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.communications import service
from marshmallow import ValidationError
from app.auth.service import get_manager_phone

from app.decorators import role_required
from app.communications.schemas import(
    issue_create_schema,
    issue_schema,
    issues_schema,
    logs_schema
)

communications_bp = Blueprint("communications", __name__)

@communications_bp.post("/issues")
@jwt_required()
@role_required("driver")
def create_issue():
    try:
        data = issue_create_schema.load(request.get_json())
    except ValidationError as err:
        return jsonify({"error": err.messages}), 400

    driver_id = int(get_jwt_identity())

    manager_phone = get_manager_phone(truck_id=data["truck_id"])

    issue = service.report_issue(
        truck_id=data["truck_id"],
        driver_id=driver_id,
        issue_type=data["issue_type"],
        description=data["description"],
        manager_phone=manager_phone,
    )
    return jsonify(issue_schema.dump(issue)), 201


@communications_bp.get("/issues")
@jwt_required()
@role_required("manager")
def get_issues():
    status = request.args.get("status")
    truck_id = request.args.get("truck_id", type=int)
    issues = service.list_issues(status=status, truck_id=truck_id)
    return jsonify(issues_schema.dump(issues)), 200


@communications_bp.patch("/issues/<int:issue_id>/resolve")
@jwt_required()
@role_required("manager")
def resolve_issue(issue_id):
    # extract manager id as an integer from JWT to pass to service.resolve_issue for audit logging
    manager_id = int(get_jwt_identity())
    issue = service.resolve_issue(issue_id, requesting_manager_id=manager_id)
    return jsonify(issue_schema.dump(issue)), 200

@communications_bp.get("/logs")
@jwt_required()
@role_required("manager")
def get_logs():
    logs = service.list_notification_logs()
    return jsonify(logs_schema.dump(logs)), 200