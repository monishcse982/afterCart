from app.db.models import Customer
from app.db.repository.customer import CustomerRepository


class CustomerService:
    def __init__(self, customer_repository: CustomerRepository) -> None:
        self.customer_repository = customer_repository

    async def get_or_create(self, issuer: str, subject: str) -> Customer:
        return await self.customer_repository.get_customer_by_identify(
            issuer=issuer,
            subject=subject,
        )
