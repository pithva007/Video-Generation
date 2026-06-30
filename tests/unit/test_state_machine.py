import pytest
from uuid import UUID
from sqlalchemy.orm import Session
from backend.app.models.job import Job, JobStatus, JobStatusHistory, WorkerCapacity
from backend.app.services.job_state_machine import JobStateMachine
from backend.app.services.job import JobService
from backend.app.models.project import Project
from backend.app.exceptions.custom_exceptions import InvalidStateTransitionError

def test_valid_transitions(db_session: Session):
    state_machine = JobStateMachine(db_session)

    # 1. Setup mock job
    job = Job(
        id=UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa"),
        project_id=UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb"),
        workspace_id=UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb"),
        status=JobStatus.CREATED
    )
    db_session.add(job)
    db_session.commit()

    # Transition: created -> queued
    state_machine.transition_to(str(job.id), JobStatus.QUEUED, reason="Submitting to queue")
    assert job.status == JobStatus.QUEUED

    # Transition: queued -> researching
    state_machine.transition_to(str(job.id), JobStatus.RESEARCHING, worker_name="worker-1")
    assert job.status == JobStatus.RESEARCHING

    # Transition: researching -> research_complete
    state_machine.transition_to(str(job.id), JobStatus.RESEARCH_COMPLETE)
    assert job.status == JobStatus.RESEARCH_COMPLETE

    # Transition: research_complete -> planning
    state_machine.transition_to(str(job.id), JobStatus.PLANNING)
    assert job.status == JobStatus.PLANNING

    # Transition: planning -> planning_complete
    state_machine.transition_to(str(job.id), JobStatus.PLANNING_COMPLETE)
    assert job.status == JobStatus.PLANNING_COMPLETE

    # Transition: planning_complete -> generating_assets
    state_machine.transition_to(str(job.id), JobStatus.GENERATING_ASSETS)
    assert job.status == JobStatus.GENERATING_ASSETS

    # Transition: generating_assets -> assets_complete
    state_machine.transition_to(str(job.id), JobStatus.ASSETS_COMPLETE)
    assert job.status == JobStatus.ASSETS_COMPLETE

    # Transition: assets_complete -> rendering
    state_machine.transition_to(str(job.id), JobStatus.RENDERING)
    assert job.status == JobStatus.RENDERING

    # Transition: rendering -> completed
    state_machine.transition_to(str(job.id), JobStatus.COMPLETED)
    assert job.status == JobStatus.COMPLETED

    # Check status history
    histories = db_session.query(JobStatusHistory).filter_by(job_id=job.id).all()
    # 9 transitions should be logged
    assert len(histories) == 9
    assert histories[0].to_status == JobStatus.QUEUED
    assert histories[1].to_status == JobStatus.RESEARCHING
    assert histories[1].worker_name == "worker-1"


def test_invalid_transitions(db_session: Session):
    state_machine = JobStateMachine(db_session)

    job = Job(
        id=UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa"),
        project_id=UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb"),
        workspace_id=UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb"),
        status=JobStatus.CREATED
    )
    db_session.add(job)
    db_session.commit()

    # Attempting created -> planning directly should raise error
    with pytest.raises(InvalidStateTransitionError):
        state_machine.transition_to(str(job.id), JobStatus.PLANNING)
        
    # Verify job status unchanged
    assert job.status == JobStatus.CREATED
