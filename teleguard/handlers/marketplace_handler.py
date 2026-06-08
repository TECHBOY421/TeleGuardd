"""Marketplace handler for buying and selling Telegram accounts"""

import logging
from telethon import Button, events
from ..core.mongo_database import mongodb
from bson import ObjectId

logger = logging.getLogger(__name__)

class MarketplaceHandler:
    def __init__(self, bot_manager):
        self.bot_manager = bot_manager
        self.bot = bot_manager.bot

    async def show_marketplace(self, event, page=0):
        """Show active marketplace listings"""
        user_id = event.sender_id
        listings = await mongodb.get_marketplace_listings()

        if not listings:
            text = "🛒 **Account Marketplace**\n\nCurrently, there are no accounts for sale. Check back later!"
            buttons = [[Button.inline("🔙 Back to Main Menu", "menu:main")]]
            await self.bot.edit_message(user_id, event.message_id, text, buttons=buttons)
            return

        text = "🛒 **Account Marketplace**\n\nBrowse available Telegram accounts:\n\n"
        buttons = []

        # Simple pagination (show 5 per page)
        start = page * 5
        end = start + 5
        current_listings = listings[start:end]

        for listing in current_listings:
            price = listing['price']
            phone = listing['phone']
            desc = listing.get('description', 'No description')
            text += f"📱 **{phone}**\n💰 Price: ${price:.2f}\n📝 {desc}\n\n"
            buttons.append([Button.inline(f"🛒 Buy {phone} - ${price:.2f}", f"market:buy:{listing['_id']}")])

        nav = []
        if page > 0:
            nav.append(Button.inline("⬅️ Previous", f"market:list:{page-1}"))
        if len(listings) > end:
            nav.append(Button.inline("Next ➡️", f"market:list:{page+1}"))

        if nav:
            buttons.append(nav)

        buttons.append([Button.inline("🔙 Back to Main Menu", "menu:main")])

        try:
            await self.bot.edit_message(user_id, event.message_id, text, buttons=buttons)
        except Exception:
            await self.bot.send_message(user_id, text, buttons=buttons)

    async def handle_sell_account(self, event, account_id):
        """Prompt for price to sell account"""
        user_id = event.sender_id
        self.bot_manager.pending_actions[user_id] = {
            "action": "market_set_price",
            "account_id": account_id
        }

        text = (
            "💰 **Sell Account**\n\n"
            "Please reply with the price you want to sell this account for (e.g., 15.50).\n\n"
            "⚠️ Once listed, the account will be visible to all users in the marketplace."
        )
        await self.bot.send_message(user_id, text)
        await event.answer("💰 Enter price")

    async def process_listing(self, event, user_id, price_str, account_id):
        """Process the actual listing of the account"""
        try:
            price = float(price_str)
            if price <= 0:
                await event.reply("❌ Price must be positive.")
                return

            success = await mongodb.list_account_for_sale(account_id, price, "Telegram account managed by TeleGuard")
            if success:
                await event.reply(f"✅ Account listed for sale at **${price:.2f}**")
            else:
                await event.reply("❌ Failed to list account.")
        except ValueError:
            await event.reply("❌ Invalid price format. Please enter a number.")
        finally:
            self.bot_manager.pending_actions.pop(user_id, None)

    async def handle_callback(self, event, user_id, data):
        """Handle marketplace-related callbacks"""
        parts = data.split(":")
        action = parts[1]

        if action == "list":
            page = int(parts[2]) if len(parts) > 2 else 0
            await self.show_marketplace(event, page)

        elif action == "buy":
            listing_id = parts[2]
            success, msg = await mongodb.purchase_account(listing_id, user_id)

            if success:
                await event.answer(f"✅ {msg}", alert=True)
                await self.show_marketplace(event)
                # Note: Ownership transfer is handled in DB method
            else:
                await event.answer(f"❌ {msg}", alert=True)

        elif action == "sell":
            account_id = parts[2]
            await self.handle_sell_account(event, account_id)
