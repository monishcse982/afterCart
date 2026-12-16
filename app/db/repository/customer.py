import logging

from app.db.models.customers import Customer

logger = logging.getLogger(__name__)


class CustomerRepository:
    @staticmethod
    async def get_customer_by_identify(issuer: str, subject: str) -> Customer:
        customer, _ = await Customer.get_or_create(
            auth_issuer=issuer,
            auth_subject=subject,
        )
        return customer
