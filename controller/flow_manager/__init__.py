"""Règles, générations, installation, vérification et réconciliation.

Le compilateur et l'adaptateur OS-Ken couvrent le socle de FM-01 et FM-02.
Les transactions asynchrones, les générations et les résultats d'installation
restent conditionnés par les décisions réellement produites par les autres
modules.
"""

from .openflow import OpenFlowRule, encode_rule
from .rules import (
    FlowPlan,
    FlowPlanError,
    REFERENCE_COOKIES,
    RuleSpec,
    build_reference_plan,
    load_topology,
    reference_cookie,
)
from .transaction import (
    GenerationOperation,
    GenerationPlan,
    GenerationTransaction,
    TransactionPhase,
    compile_generation,
    generation_cookie,
    rolled_back_result,
    unavailable_result,
)

__all__ = [
    "FlowPlan",
    "FlowPlanError",
    "OpenFlowRule",
    "REFERENCE_COOKIES",
    "RuleSpec",
    "build_reference_plan",
    "encode_rule",
    "load_topology",
    "reference_cookie",
    "GenerationOperation",
    "GenerationPlan",
    "GenerationTransaction",
    "TransactionPhase",
    "compile_generation",
    "generation_cookie",
    "rolled_back_result",
    "unavailable_result",
]
