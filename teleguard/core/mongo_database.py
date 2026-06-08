"""MongoDB Database Configuration for TeleGuard"""

import logging
import os
from typing import Any, Dict, Optional

from motor.motor_asyncio import AsyncIOMotorClient
from ..utils.data_encryption import DataEncryption

logger = logging.getLogger(__name__)


class MongoDB:
    def __init__(self):
        self.client = None
        self.db = None

    async def connect(self):
        """Connect to MongoDB"""
        mongo_uri = os.getenv("MONGO_URI")
        if not mongo_uri:
            raise ValueError("MONGO_URI environment variable required")

        self.client = AsyncIOMotorClient(mongo_uri)
        self.db = self.client.teleguard

        # Test connection
        await self.client.admin.command("ping")
        logger.info("Connected to MongoDB")

    async def disconnect(self):
        """Disconnect from MongoDB"""
        if self.client:
            self.client.close()

    # User operations
    async def create_user(self, telegram_id: int, **kwargs):
        """Create or update user"""
        user_data = {"telegram_id": telegram_id, "developer_mode": False, **kwargs}
        await self.db.users.update_one(
            {"telegram_id": telegram_id}, {"$set": user_data}, upsert=True
        )

    async def get_user(self, telegram_id: int):
        """Get user by telegram_id"""
        user = await self.db.users.find_one({"telegram_id": telegram_id})
        return user

    # Account operations
    async def create_account(self, user_id: int, phone: str, **kwargs):
        """Create account"""
        account_data = {
            "user_id": user_id,
            "phone": phone,
            "name": phone,
            "is_active": True,
            "otp_destroyer_enabled": False,
            **kwargs,
        }
        result = await self.db.accounts.insert_one(account_data)
        return str(result.inserted_id)

    async def get_user_accounts(self, user_id: int):
        """Get all accounts for user"""
        cursor = self.db.accounts.find({"user_id": user_id})
        accounts = await cursor.to_list(length=None)
        return accounts

    async def get_account(self, account_id: str):
        """Get account by ID"""
        from bson import ObjectId

        account = await self.db.accounts.find_one({"_id": ObjectId(account_id)})
        return account

    async def update_account(self, account_id: str, **kwargs):
        """Update account"""
        from bson import ObjectId

        await self.db.accounts.update_one(
            {"_id": ObjectId(account_id)}, {"$set": kwargs}
        )

    async def delete_account(self, account_id: str):
        """Delete account"""
        from bson import ObjectId

        await self.db.accounts.delete_one({"_id": ObjectId(account_id)})

    async def get_account_by_phone(self, user_id: int, phone: str):
        """Get account by phone number"""
        account = await self.db.accounts.find_one({"user_id": user_id, "phone": phone})
        return account

    async def add_audit_entry(self, account_id: str, entry: dict):
        """Add audit log entry to account"""
        from bson import ObjectId
        import time
        
        entry["timestamp"] = time.time()
        await self.db.accounts.update_one(
            {"_id": ObjectId(account_id)},
            {"$push": {"audit_log": entry}}
        )

    async def get_active_accounts(self, user_id: int):
        """Get active accounts for user"""
        cursor = self.db.accounts.find({"user_id": user_id, "is_active": True})
        accounts = await cursor.to_list(length=None)
        return accounts

    # Premium and Balance Operations
    async def get_user_balance(self, telegram_id: int) -> float:
        """Get user balance"""
        user = await self.get_user(telegram_id)
        return user.get("balance", 0.0) if user else 0.0

    async def update_user_balance(self, telegram_id: int, amount: float):
        """Update user balance (can be positive or negative)"""
        await self.db.users.update_one(
            {"telegram_id": telegram_id},
            {"$inc": {"balance": amount}},
            upsert=True
        )

    async def set_premium_status(self, telegram_id: int, is_premium: bool, duration_days: int = 0):
        """Set user premium status"""
        import time
        expiry = 0
        if is_premium and duration_days > 0:
            expiry = int(time.time()) + (duration_days * 86400)

        await self.db.users.update_one(
            {"telegram_id": telegram_id},
            {"$set": {
                "is_premium": is_premium,
                "premium_expiry": expiry
            }},
            upsert=True
        )

    async def is_premium(self, telegram_id: int) -> bool:
        """Check if user is currently premium"""
        import time
        user = await self.get_user(telegram_id)
        if not user:
            return False

        is_prem = user.get("is_premium", False)
        expiry = user.get("premium_expiry", 0)

        if is_prem and expiry > 0 and time.time() > expiry:
            # Premium expired
            await self.set_premium_status(telegram_id, False)
            return False

        return is_prem

    # Marketplace Operations
    async def list_account_for_sale(self, account_id: str, price: float, description: str = ""):
        """List an account for sale in the marketplace"""
        from bson import ObjectId
        import time

        account = await self.get_account(account_id)
        if not account:
            return False

        listing = {
            "account_id": ObjectId(account_id),
            "seller_id": account["user_id"],
            "phone": account["phone"],
            "price": price,
            "description": description,
            "status": "active",
            "created_at": time.time()
        }

        await self.db.marketplace.insert_one(listing)
        await self.update_account(account_id, for_sale=True, sale_price=price)
        return True

    async def get_marketplace_listings(self):
        """Get all active marketplace listings"""
        cursor = self.db.marketplace.find({"status": "active"})
        return await cursor.to_list(length=None)

    async def purchase_account(self, listing_id: str, buyer_id: int):
        """Process account purchase"""
        from bson import ObjectId
        import time

        listing = await self.db.marketplace.find_one({"_id": ObjectId(listing_id)})
        if not listing or listing["status"] != "active":
            return False, "Listing not found or already sold"

        seller_id = listing["seller_id"]
        price = listing["price"]
        account_id = str(listing["account_id"])

        # Check buyer balance
        buyer_balance = await self.get_user_balance(buyer_id)
        if buyer_balance < price:
            return False, "Insufficient balance"

        # Execute transaction
        await self.update_user_balance(buyer_id, -price)
        await self.update_user_balance(seller_id, price)

        # Transfer account ownership
        await self.db.accounts.update_one(
            {"_id": ObjectId(account_id)},
            {"$set": {
                "user_id": buyer_id,
                "for_sale": False,
                "last_transfer_at": time.time()
            }}
        )

        # Update listing status
        await self.db.marketplace.update_one(
            {"_id": ObjectId(listing_id)},
            {"$set": {"status": "sold", "buyer_id": buyer_id, "sold_at": time.time()}}
        )

        # Record transactions
        await self.record_transaction(buyer_id, "purchase", -price, f"Purchased account {listing['phone']}")
        await self.record_transaction(seller_id, "sale", price, f"Sold account {listing['phone']}")

        return True, "Purchase successful"

    # Transaction Operations
    async def record_transaction(self, telegram_id: int, type: str, amount: float, description: str):
        """Record a transaction in history"""
        import time
        transaction = {
            "telegram_id": telegram_id,
            "type": type, # deposit, purchase, sale, premium
            "amount": amount,
            "description": description,
            "timestamp": time.time()
        }
        await self.db.transactions.insert_one(transaction)

    async def get_transaction_history(self, telegram_id: int, limit: int = 10):
        """Get user's transaction history"""
        cursor = self.db.transactions.find({"telegram_id": telegram_id}).sort("timestamp", -1).limit(limit)
        return await cursor.to_list(length=None)


# Global MongoDB instance
mongodb = MongoDB()


async def init_db():
    """Initialize MongoDB connection"""
    await mongodb.connect()


async def get_db():
    """Get MongoDB database instance"""
    return mongodb.db
