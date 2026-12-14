"""Collection job status definitions and transition guards."""

from app.models.collection_job import CollectionJobStatus

TERMINAL_JOB_STATUSES = {
    CollectionJobStatus.COMPLETED,
    CollectionJobStatus.PARTIALLY_COMPLETED,
    CollectionJobStatus.FAILED,
    CollectionJobStatus.CANCELLED,
}

CANCELLABLE_JOB_STATUSES = {
    CollectionJobStatus.PENDING,
    CollectionJobStatus.QUEUED,
    CollectionJobStatus.RUNNING,
}


def can_cancel_job(status: CollectionJobStatus) -> bool:
    """Return True if a job in the given state can be cancelled."""
    return status in CANCELLABLE_JOB_STATUSES
