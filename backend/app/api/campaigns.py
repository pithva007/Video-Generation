from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_active_workspace, get_current_user, get_llm_provider
from backend.app.core.database import get_db
from backend.app.exceptions.custom_exceptions import NotFoundError
from backend.app.models.campaign import Campaign
from backend.app.models.job import Job
from backend.app.models.project import Project
from backend.app.models.user import User
from backend.app.schemas.campaign import (
    CampaignCreate,
    CampaignDetailResponse,
    CampaignItemStatus,
    CampaignResponse,
)
from backend.app.services.campaign_service import CampaignService

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


@router.post("", response_model=CampaignResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_campaign(
    payload: CampaignCreate,
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    db: Session = Depends(get_db),
    llm=Depends(get_llm_provider),
) -> CampaignResponse:
    """One topic in → N distinct, identity-consistent video pipelines out (async fan-out)."""
    service = CampaignService(db, llm)
    campaign = await service.create_campaign(payload, user_id=str(current_user.id), workspace_id=str(workspace_id))
    return CampaignResponse(
        campaign_id=campaign.id,
        identity_kit_id=campaign.identity_kit_id,
        status=campaign.status,
        variation_count=campaign.variation_count,
        lane=campaign.lane,
        created_at=campaign.created_at,
    )


@router.get("", response_model=List[CampaignResponse])
async def list_campaigns(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    db: Session = Depends(get_db),
) -> List[CampaignResponse]:
    rows = (
        db.query(Campaign)
        .filter(Campaign.workspace_id == workspace_id)
        .order_by(Campaign.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [
        CampaignResponse(
            campaign_id=c.id,
            identity_kit_id=c.identity_kit_id,
            status=c.status,
            variation_count=c.variation_count,
            lane=c.lane,
            created_at=c.created_at,
        )
        for c in rows
    ]


@router.get("/{campaign_id}", response_model=CampaignDetailResponse)
async def get_campaign(
    campaign_id: UUID,
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    db: Session = Depends(get_db),
) -> CampaignDetailResponse:
    """Campaign progress with the latest job status of every variation."""
    campaign = db.query(Campaign).filter_by(id=campaign_id).first()
    if not campaign or str(campaign.workspace_id) != str(workspace_id):
        raise NotFoundError("Campaign not found.")

    projects = db.query(Project).filter(Project.campaign_id == campaign_id, Project.is_deleted.is_(False)).all()
    items: List[CampaignItemStatus] = []
    for p in projects:
        latest_job = (
            db.query(Job)
            .filter(Job.project_id == p.id, Job.is_deleted.is_(False))
            .order_by(Job.created_at.desc())
            .first()
        )
        items.append(CampaignItemStatus(
            project_id=p.id,
            title=p.title,
            hook_label=getattr(p, "hook_label", None),
            job_id=latest_job.id if latest_job else None,
            job_status=latest_job.status.value if latest_job else None,
        ))

    return CampaignDetailResponse(
        campaign_id=campaign.id,
        topic=campaign.topic,
        status=campaign.status,
        lane=campaign.lane,
        variation_count=campaign.variation_count,
        identity_kit_id=campaign.identity_kit_id,
        failure_reason=campaign.failure_reason,
        items=items,
        created_at=campaign.created_at,
    )
