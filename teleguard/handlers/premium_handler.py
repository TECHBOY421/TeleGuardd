"""Premium management handler"""

import logging
from telethon import Button, events
from ..core.mongo_database import mongodb

logger = logging.getLogger(__name__)

class PremiumHandler:
    def __init__(self, bot_manager):
        self.bot_manager = bot_manager
        self.bot = bot_manager.bot

    async def show_premium_menu(self, event):
        """Show premium membership menu"""
        user_id = event.sender_id
        is_premium = await mongodb.is_premium(user_id)
        balance = await mongodb.get_user_balance(user_id)

        status_text = "💎 **Premium Member**" if is_premium else "⚪ **Free Member**"

        text = (
            f"💎 **TeleGuard Premium**\n\n"
            f"Current Status: {status_text}\n"
            f"Your Balance: **${balance:.2f}**\n\n"
            "**Premium Features:**\n"
            "• Up to 50 Telegram accounts (Free: 5)\n"
            "• Advanced Activity Simulation\n"
            "• Priority Support\n"
            "• Zero Ads in Marketplace\n"
            "• Exclusive Automation Tools\n\n"
            "**Select a plan:**"
        )

        buttons = [
            [Button.inline("⭐ Monthly - $9.99", "premium:buy:30:9.99")],
            [Button.inline("🌟 Yearly - $89.99", "premium:buy:365:89.99")],
            [Button.inline("💰 Add Balance", "premium:deposit")],
            [Button.inline("🔙 Back to Main Menu", "menu:main")]
        ]

        try:
            await self.bot.edit_message(user_id, event.message_id, text, buttons=buttons)
        except Exception:
            await self.bot.send_message(user_id, text, buttons=buttons)

    async def handle_callback(self, event, user_id, data):
        """Handle premium-related callbacks"""
        parts = data.split(":")
        action = parts[1]

        if action == "buy":
            days = int(parts[2])
            price = float(parts[3])

            balance = await mongodb.get_user_balance(user_id)
            if balance < price:
                await event.answer("❌ Insufficient balance! Please deposit first.", alert=True)
                return

            await mongodb.update_user_balance(user_id, -price)
            await mongodb.set_premium_status(user_id, True, days)
            await mongodb.record_transaction(user_id, "premium", -price, f"Purchased {days} days premium")

            await event.answer("🎉 Premium activated! Enjoy your new features.", alert=True)
            await self.show_premium_menu(event)

        elif action == "deposit":
            text = (
                "💰 **Deposit Funds**\n\n"
                "To add balance to your account, please contact our support at @ContactXYZrobot\n\n"
                "Mention your User ID: `" + str(user_id) + "`"
            )
            buttons = [[Button.inline("🔙 Back", "premium:main")]]
            await self.bot.edit_message(user_id, event.message_id, text, buttons=buttons)
            await event.answer("💰 Contact support to deposit")

        elif action == "main":
            await self.show_premium_menu(event)
