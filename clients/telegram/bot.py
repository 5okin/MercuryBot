from typing import Self
import html
import aiohttp
from utils import environment

logger = environment.logging.getLogger("bot.telegram")


class MyClient:

    def __new__(cls) -> None | Self:
        '''
        Check if running in dev mode
        '''
        if environment.DEVELOPMENT:
            logger.debug("Telegram doesn't run in development")
            return None
        return super(MyClient, cls).__new__(cls)

    def __init__(self) -> None:       
        self.name = "telegram"
        self.token = environment.TELEGRAM_BOT_TOKEN
        self.chat_id = environment.TELEGRAM_CHAT_ID
        self.api_url = f"https://api.telegram.org/bot{self.token}"

    async def get_subscriber_count(self) -> dict[str, int | str]:
        if self.chat_id is None:
            return {}

        try:
            async with aiohttp.request(
                "GET",
                f"{self.api_url}/getChatMemberCount",
                params={"chat_id": self.chat_id}
            ) as response:
                response.raise_for_status()
                result = await response.json()
                return {"name": self.name, "followers_count": result["result"]}
        except Exception:
            logger.warning("Telegram failed to retrieve follower count")
            return {}

    # MARK: post
    async def post(self, store) -> str:

        if self.token is None or self.chat_id is None:
            return "Failed"

        active_deals = [deal for deal in store.data or [] if deal.active_deal]

        deals = [
            f'• <a href="{deal.url}">{deal.title}</a>\n'
            f'Free until: {store.get_date(deal, "end", True)}'
            for deal in active_deals
        ]
        header = f"🕹️ Free games on {store.service_name} 🕹️"
        caption = f"{header}\n\n" + "\n\n".join(deals) + "\n\u200B"

        try:
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                form = aiohttp.FormData()
                form.add_field("chat_id", self.chat_id)
                form.add_field("caption", caption)
                form.add_field("parse_mode", "HTML")
                form.add_field("show_caption_above_media", "true")
                form.add_field(
                    "video",
                    store.video.getvalue(),
                    filename="games.mp4",
                    content_type="video/mp4",
                )
                async with session.post(
                    f"{self.api_url}/sendVideo",
                    data=form,
                ) as response:
                    response.raise_for_status()
        except Exception:
            logger.error(
                "Failed to create Telegram post: %s",
                extra={"_store_name": store.name}
            )
            return "Failed"

        return "Posted"
