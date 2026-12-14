import datetime
from collections.abc import Callable

import pytest
from conftest import account_with_person

from apps.identity.models import User
from apps.regulatory_framework.models import (
    FrameworkNode,
    FrameworkNodeType,
    FrameworkVersion,
    RegulatoryFramework,
    RegulatoryInstrument,
    VerificationStatus,
)
from apps.regulatory_framework.tests.helpers import establish_source


@pytest.fixture
def framework(db: None) -> RegulatoryFramework:
    return RegulatoryFramework.objects.create(
        code="test-model", domain="other", name="Modelo de prueba"
    )


@pytest.fixture
def instrument(db: None) -> RegulatoryInstrument:
    return RegulatoryInstrument.objects.create(
        issuing_authority="Autoridad de prueba",
        document_type="agreement",
        number="01",
        year=2025,
        official_name="Instrumento de prueba",
    )


@pytest.fixture
def node_types(framework: RegulatoryFramework) -> list[FrameworkNodeType]:
    return [
        FrameworkNodeType.objects.create(framework=framework, code=code, name=code, level=level)
        for level, code in enumerate(["factor", "characteristic", "aspect"])
    ]


@pytest.fixture
def draft_version(framework: RegulatoryFramework) -> FrameworkVersion:
    version = FrameworkVersion.objects.create(
        framework=framework,
        label="v1",
        effective_from=datetime.date(2026, 1, 1),
        verification_status=VerificationStatus.INSTITUTIONALLY_VALIDATED,
    )
    source = RegulatoryInstrument.objects.create(
        issuing_authority="Autoridad validada",
        document_type="agreement",
        number="99",
        year=2025,
        official_name="Fuente validada",
        verification_status=VerificationStatus.INSTITUTIONALLY_VALIDATED,
    )
    establish_source(source)
    version.instruments.add(source)
    return version


@pytest.fixture
def publisher(db: None, grant: Callable[..., object]) -> User:
    user = account_with_person("publisher", password="A-strong-password-1")
    grant(
        user,
        [
            "regulatory_framework.publish_frameworkversion",
            "regulatory_framework.change_frameworkversion",
            "regulatory_framework.validate_content",
        ],
    )
    return user


@pytest.fixture
def make_node(
    draft_version: FrameworkVersion, node_types: list[FrameworkNodeType]
) -> Callable[..., FrameworkNode]:
    def _make(
        code: str,
        level: int = 0,
        parent: FrameworkNode | None = None,
        status: str = VerificationStatus.INSTITUTIONALLY_VALIDATED,
    ) -> FrameworkNode:
        return FrameworkNode.objects.create(
            version=draft_version,
            node_type=node_types[level],
            code=code,
            name=code,
            parent=parent,
            verification_status=status,
        )

    return _make
