"""Phase 8 Global Data Intelligence & Multi-Source Connector Ecosystem."""

from app.connectors.contracts import (
    AvailabilityState,
    ConnectorAdapter,
    ConnectorCategory,
    ConnectorDescriptor,
    ConnectorHealthResult,
    ConnectorLifecycleState,
    MatchClassification,
    ProvenanceOrigin,
)
from app.connectors.registry import UnifiedConnectorRegistry, build_unified_connector_registry
from app.connectors.service import ConnectorEcosystemService

__all__ = [
    "AvailabilityState",
    "ConnectorAdapter",
    "ConnectorCategory",
    "ConnectorDescriptor",
    "ConnectorEcosystemService",
    "ConnectorHealthResult",
    "ConnectorLifecycleState",
    "MatchClassification",
    "ProvenanceOrigin",
    "UnifiedConnectorRegistry",
    "build_unified_connector_registry",
]
