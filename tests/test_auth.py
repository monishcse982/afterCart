"""JWT and bearer-header checks at the authentication boundary."""

import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from pydantic import SecretStr

from app.api.services.auth import get_authenticated_customer
from app.api.services.internal_auth import (
    get_internal_customer,
    issue_internal_delegation,
)
from app.core.config import settings
from app.core.exceptions import UnauthorizedError
from app.db.models.customers import Customer
from app.utils.api_utils import extract_bearer_token
from app.utils.cognito import verify_cognito_access_token

ISSUER = "https://cognito.example.test/pool"
CLIENT_ID = "public-client"


class BearerHeaderTests(unittest.TestCase):
    def test_accepts_bearer_scheme(self) -> None:
        self.assertEqual(extract_bearer_token("Bearer abc.def"), "abc.def")
        self.assertEqual(extract_bearer_token("bearer abc.def"), "abc.def")

    def test_rejects_missing_or_malformed_header(self) -> None:
        for header in (None, "", "Basic abc", "Bearer", "Bearer one two"):
            with self.subTest(header=header), self.assertRaises(HTTPException) as error:
                extract_bearer_token(header)
            self.assertEqual(error.exception.status_code, 401)


class CognitoTokenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self) -> None:
        self.issuer_patch = patch.object(settings, "cognito_issuer", ISSUER)
        self.client_patch = patch.object(settings, "cognito_client_id", CLIENT_ID)
        self.jwks_patch = patch(
            "app.utils.cognito._jwks_client",
            return_value=SimpleNamespace(
                get_signing_key_from_jwt=lambda _token: SimpleNamespace(
                    key=self.private_key.public_key()
                )
            ),
        )
        self.issuer_patch.start()
        self.client_patch.start()
        self.jwks_patch.start()
        self.addCleanup(self.issuer_patch.stop)
        self.addCleanup(self.client_patch.stop)
        self.addCleanup(self.jwks_patch.stop)

    def token(self, key=None, **overrides) -> str:
        claims = {
            "iss": ISSUER,
            "sub": "stable-cognito-sub",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            "token_use": "access",
            "client_id": CLIENT_ID,
        }
        claims.update(overrides)
        return jwt.encode(claims, key or self.private_key, algorithm="RS256")

    def test_valid_access_token_returns_verified_identity(self) -> None:
        claims = verify_cognito_access_token(self.token())
        self.assertEqual((claims["iss"], claims["sub"]), (ISSUER, "stable-cognito-sub"))

    def test_rejects_wrong_issuer_client_type_expiry_and_signature(self) -> None:
        invalid_tokens = (
            self.token(iss="https://other.example.test/pool"),
            self.token(client_id="other-client"),
            self.token(token_use="id"),
            self.token(exp=datetime.now(UTC) - timedelta(seconds=1)),
            self.token(key=self.other_key),
        )
        for token in invalid_tokens:
            with self.subTest(token=token[:20]), self.assertRaises(UnauthorizedError):
                verify_cognito_access_token(token)


class InternalDelegationTests(unittest.IsolatedAsyncioTestCase):
    async def test_requires_service_token_and_matching_delegation(self) -> None:
        customer = Customer(id=uuid4(), auth_issuer=ISSUER, auth_subject="subject")
        with (
            patch.object(settings, "cognito_internal_client_id", "service-client"),
            patch.object(settings, "cognito_internal_scope", "aftercart/internal.read"),
            patch.object(settings, "internal_delegation_secret", SecretStr("x" * 32)),
            patch(
                "app.api.services.internal_auth.verify_cognito_access_token",
                return_value={
                    "sub": "service-client",
                    "scope": "aftercart/internal.read",
                },
            ) as verify,
            patch.object(Customer, "get_or_none", new_callable=AsyncMock) as lookup,
        ):
            lookup.return_value = customer
            delegation = issue_internal_delegation(customer)
            result = await get_internal_customer("service-token", delegation)
            self.assertIs(result, customer)
            self.assertEqual(lookup.await_args.kwargs["id"], customer.id)
            self.assertEqual(
                verify.call_args.kwargs["expected_client_id"], "service-client"
            )

            with self.assertRaises(UnauthorizedError):
                await get_internal_customer("service-token", None)

    async def test_rejects_delegation_for_wrong_scope(self) -> None:
        customer = Customer(id=uuid4(), auth_issuer=ISSUER, auth_subject="subject")
        with (
            patch.object(settings, "cognito_internal_client_id", "service-client"),
            patch.object(settings, "internal_delegation_secret", SecretStr("x" * 32)),
            patch(
                "app.api.services.internal_auth.verify_cognito_access_token",
                return_value={
                    "sub": "service-client",
                    "scope": settings.cognito_internal_scope,
                },
            ),
        ):
            delegation = issue_internal_delegation(customer)
            claims = jwt.decode(
                delegation,
                "x" * 32,
                algorithms=["HS256"],
                options={"verify_aud": False},
            )
            claims["scope"] = "orders:write"
            invalid = jwt.encode(claims, "x" * 32, algorithm="HS256")
            with self.assertRaises(UnauthorizedError):
                await get_internal_customer("service-token", invalid)

    async def test_rejects_service_token_without_required_scope(self) -> None:
        customer = Customer(id=uuid4(), auth_issuer=ISSUER, auth_subject="subject")
        with (
            patch.object(settings, "cognito_internal_client_id", "service-client"),
            patch.object(settings, "internal_delegation_secret", SecretStr("x" * 32)),
            patch(
                "app.api.services.internal_auth.verify_cognito_access_token",
                return_value={"sub": "service-client", "scope": "other:read"},
            ),
            patch.object(Customer, "get_or_none", new_callable=AsyncMock) as lookup,
        ):
            with self.assertRaises(UnauthorizedError):
                await get_internal_customer(
                    "service-token", issue_internal_delegation(customer)
                )
            lookup.assert_not_awaited()


class CustomerResolutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_uses_verified_issuer_and_subject_for_customer_lookup(self) -> None:
        customer = Customer(id=uuid4(), auth_issuer=ISSUER, auth_subject="subject")
        service = SimpleNamespace(get_or_create=AsyncMock(return_value=customer))
        with patch(
            "app.api.services.auth.verify_cognito_access_token",
            return_value={"iss": ISSUER, "sub": "subject"},
        ):
            result = await get_authenticated_customer("access-token", service)
        self.assertIs(result, customer)
        service.get_or_create.assert_awaited_once_with(issuer=ISSUER, subject="subject")

    async def test_does_not_lookup_customer_for_invalid_token(self) -> None:
        service = SimpleNamespace(get_or_create=AsyncMock())
        with patch(
            "app.api.services.auth.verify_cognito_access_token",
            side_effect=UnauthorizedError(message="Invalid or expired token"),
        ):
            with self.assertRaises(UnauthorizedError):
                await get_authenticated_customer("invalid-token", service)
        service.get_or_create.assert_not_awaited()

    async def test_rejects_soft_deleted_customer(self) -> None:
        customer = Customer(
            id=uuid4(), auth_issuer=ISSUER, auth_subject="subject", is_deleted=True
        )
        service = SimpleNamespace(get_or_create=AsyncMock(return_value=customer))
        with patch(
            "app.api.services.auth.verify_cognito_access_token",
            return_value={"iss": ISSUER, "sub": "subject"},
        ):
            with self.assertRaises(HTTPException) as error:
                await get_authenticated_customer("access-token", service)
        self.assertEqual(error.exception.status_code, 403)
