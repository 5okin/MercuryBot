from datetime import datetime, timezone
from typing import Self
import io, os
import asyncio
from PIL import Image
import gc

from utils.makejson import GameDeal, append_game_deal 
from stores._store import Store


class Main(Store):
    '''
    Epic store 
    '''
    def __init__(
        self, *,
        name='epic',
        id='1',
        discord_emoji=os.getenv('DISCORD_EPIC_EMOJI'),
        service_name='Epic Games',
        url='https://www.epicgames.com/store/us-US/product/',
        twitter_notification = True,
        bsky_notification = True,
        telegram_notification = True,
        **kwargs
    ) -> None:

        self.page = 'https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions'
        self.checkout_url_template = 'https://store.epicgames.com/purchase?{slugs}#/free-checkout'
        self.checkout_url = None
        self.giveawayUrl = 'https://store.epicgames.com/en-US/free-games'
        
        super().__init__(
            name = name,
            id = id,
            discord_emoji = discord_emoji,
            service_name = service_name,
            url = url,
            twitter_notification = twitter_notification,
            bsky_notification = bsky_notification,
            telegram_notification = telegram_notification,
            **kwargs
        )

    #MARK: process_data
    async def process_data(self, pages) -> bool:
        """
        Main epic scraper
        """
        if not pages:
            return False

        deals = []
        game_list = pages['data']['Catalog']['searchStore']['elements']
        for game in game_list:

            if game['promotions'] is not None:
                game_name = game['title']

                if (game['catalogNs']['mappings'] is not None) and (len(game['catalogNs']['mappings'])):
                    product_url = game['catalogNs']['mappings'][0]['pageSlug']
                    game_url = self.url + product_url
                elif game['productSlug'] and game['productSlug'] != "[]":
                    # When gift is opened (Xmas, etc) productSlug is []
                    product_url = game['productSlug']
                    game_url = self.url + product_url
                else:
                    game_url = 'https://store.epicgames.com/en-US/free-games'

                # Get the game image
                try:
                    tall_image_url = None
                    wide_image_url = None

                    # Loop through the key images
                    for _, image in enumerate(game['keyImages']):
                        image_type = image['type']

                        if (image_type in ["VaultClosed", "VaultOpen"]) is True:
                            wide_image_url = str(image['url'])

                        if wide_image_url and tall_image_url:
                            break

                        if "Tall" in image_type:
                            tall_image_url = str(image['url'])
                        elif "Wide" in image_type:
                            wide_image_url = str(image['url'])

                except Exception as e:
                    tall_image_url = wide_image_url = str(game['keyImages'][0]['url'])

                # Current deal
                if game['promotions']['promotionalOffers']:
                    if game['price']['totalPrice']['fmtPrice']['discountPrice'] == "0":
                        offer = game['promotions']['promotionalOffers'][0]['promotionalOffers'][0]
                        startDate = datetime.strptime(offer['startDate'], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
                        endDate = datetime.strptime(offer['endDate'], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
                        product_slug = game['offerMappings'][0]['pageSlug'] if game['offerMappings'] else None
                        checkout_slug = await self.get_checkout_offer(product_slug) if product_slug else None
                        game_data = GameDeal(
                            title=game_name,
                            url=game_url,
                            active_deal=True,
                            image=tall_image_url,
                            wide_image=wide_image_url,
                            offer_from=startDate,
                            offer_until=endDate,
                            checkout_slug=checkout_slug
                        )
                        deals = append_game_deal(deals, game_data)

                # Upcoming deal
                if game['promotions']['upcomingPromotionalOffers']:
                    for offer in game['promotions']['upcomingPromotionalOffers'][0]['promotionalOffers']:
                        if offer['discountSetting']['discountPercentage'] == 0:
                            offer =  game['promotions']['upcomingPromotionalOffers'][0]['promotionalOffers'][0]
                            startDate = datetime.strptime(offer['startDate'], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
                            endDate = datetime.strptime(offer['endDate'], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
                            game_data = GameDeal(
                                title=game_name,
                                url=game_url,
                                active_deal=False,
                                image=tall_image_url,
                                wide_image=wide_image_url,
                                offer_from=startDate,
                                offer_until=endDate
                            )
                            deals = append_game_deal(deals, game_data)
        del game_list
        return await self.compare(deals)
    

    # MARK: get checkout offer
    async def get_checkout_offer(self, product_slug):
        url = (
            'https://store.epicgames.com/graphql'
            '?operationName=getMappingByPageSlug'
            f'&variables={{"pageSlug":"{product_slug}","locale":"en-US"}}'
            '&extensions={"persistedQuery":{"version":1,"sha256Hash":"781fd69ec8116125fa8dc245c0838198cdf5283e31647d08dfa27f45ee8b1f30"}}'
        )
        response = (await self.request_data_playwright(url, return_response=True))['response']
        data = self.cleanup_json_response(response).get('data')
        
        assert data is not None
        namespace = data.get('StorePageMapping').get('mapping').get('mappings').get('offer').get('namespace')
        id = data.get('StorePageMapping').get('mapping').get('mappings').get('offer').get('id') 

        return  f"offers=1-{namespace}-{id}"


    #MARK: combined GIF
    async def make_gif_image(self, wide:bool=False, status: bool | None = None, size: int = 1):
        """
        Generates a gif from the given list of images
        """
        if not self.data : return
        arr = io.BytesIO()
        curr_images, next_images, combined_images = [], [], []

        active_games = [game for game in self.data if game.active_deal]
        future_games = [game for game in self.data if not game.active_deal]

        all_have_tall_img = all(game.image for game in self.data)

        if (all_have_tall_img):
            image_active = [self.fetch_image(game.image) for game in active_games if game.image]
            image_future = [self.fetch_image(game.image) for game in future_games if game.image]
        else:
            image_active = [self.fetch_image(game.wide_image) for game in active_games if game.wide_image]
            image_future = [self.fetch_image(game.wide_image) for game in future_games if game.wide_image]
        
        active_images, future_images = await asyncio.gather(
            asyncio.gather(*image_active),
            asyncio.gather(*image_future)
        )

        curr_images = [img for img in active_images if img]
        next_images = [img for img in future_images if img]

        if (not next_images or status):
            return await super().make_gif_image(wide, status, size)

        if len(curr_images) >= len(next_images):
            for index, image in enumerate(curr_images):
                if index < len(next_images):
                    new_image = Image.new('RGB', (image.size[0] + next_images[index].size[0], image.size[1]), 0)
                    new_image.paste(image, (0, 0))
                    new_image.paste(next_images[index], (image.size[0], 0))
                    combined_images.append(new_image)
                else:
                    new_image = Image.new('RGB', (image.size[0] + next_images[len(next_images) - 1].size[0], image.size[1]), 0)
                    new_image.paste(image, (0, 0))
                    new_image.paste(next_images[len(next_images) - 1], (image.size[0], 0))
                    combined_images.append(new_image)
        else:
            for index, image in enumerate(next_images):
                if index < len(curr_images):
                    new_image = Image.new('RGB', (curr_images[index].size[0] + next_images[index].size[0], image.size[1]), 0)
                    new_image.paste(curr_images[index], (0, 0))
                    new_image.paste(image, (curr_images[index].size[0], 0))
                    combined_images.append(new_image)
                else:
                    new_image = Image.new('RGB', (curr_images[len(curr_images) - 1].size[0] + image.size[0], image.size[1]), 0)
                    new_image.paste(curr_images[len(curr_images) - 1], (0, 0))
                    new_image.paste(image, (curr_images[len(curr_images) - 1].size[0], 0))
                    combined_images.append(new_image)

        combined_images[0].save(arr, format='GIF', append_images=combined_images[1:], save_all=True, duration=2000, loop=0)
        arr.seek(0)
        
        for img in curr_images + next_images + combined_images:
            try:
                img.close()
            except Exception:
                pass
        
        del curr_images, next_images, combined_images
        gc.collect()

        return arr

    #MARK: Scheduler
    async def scheduler(self) -> Self:
        if not self.data:
            await asyncio.sleep(self.scheduler_time)
            return self

        offer_end_dates = [deal.offer_until for deal in self.data if deal.offer_until is not None]
        if offer_end_dates:
            date = min(offer_end_dates)

            now = datetime.now(timezone.utc).replace(microsecond=0)
            delta = date - now

            # Deal already live, wait before fetching
            if delta.total_seconds() <= 1:
                self.logger.info(f"{self.name}:: New deals live, waiting {self.new_deal_delay/60:.2f} minutes to fetch")
                await asyncio.sleep(self.new_deal_delay)
                return self
        
            # Deal ends within 24h wait until it ends
            elif delta.total_seconds() <= 86400:
                self.logger.info(f"{self.name}:: Waiting for {delta.total_seconds()}", extra={
                    '_game_time': date,
                    '_datetime.now': now
                })

                await asyncio.sleep(delta.total_seconds())
                return await self.scheduler()
        # Regular scheduled check
        await asyncio.sleep(self.scheduler_time)
        return self

    async def set_images(self) -> None:
        self.image = await self.make_gif_image()
        self.image_twitter = await self.make_gif_image(True, status=True, size=2)

    #MARK: get
    async def get(self) -> bool:
        """
        Runs epic data check, fetch and compile

        returns 0 if nothing changed 
        returns 1 if new data was found
        """
        if await self.process_data(await self.request_data(self.page)):
            return True
        return False


if __name__ == "__main__":
    # run with python -m stores.epic
    from utils import environment
    from utils.database import Database
    Database.connect(environment.DB)

    store = Main()
    asyncio.run(store.get())
    print(store.data)
