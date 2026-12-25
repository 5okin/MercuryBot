# coding=utf-8

import itertools
import os
import asyncio
import importlib
import psutil, tracemalloc, gc, ctypes

from utils.database import Database
from utils import environment

import clients.discord.bot as discord_module
import clients.twitter.bot as twitter
import clients.blueSky.bot as blueSky
import clients.telegram.bot as telegram_module

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from stores._store import Store

logger = environment.logging.getLogger("bot.main")
shutdown_flag_is_set: bool = False
modules = []

#MARK: load modules
def load_modules() -> list:
    """Imports and instances all the modules automagically."""

    stores_dir = os.path.join( os.path.dirname(os.path.abspath(__file__)), "stores")
    for filename in sorted(os.listdir(stores_dir)):
        module_name, module_extension = os.path.splitext(filename)
        if module_extension != ".py" or module_name.startswith('_'):
            continue

        try:
            imported_module = importlib.import_module(f"stores.{module_name}")
            modules.append(getattr(imported_module, "Main")())
        except Exception:
            logger.error("Error while loading module", extra={"_module_name": module_name})

    if not modules:
        logger.error("Program is exiting because no modules were loaded")
        import sys
        sys.exit(1)
    return modules

load_modules()

discord = discord_module.MyClient(modules)
Database.initialize(modules)
Database.connect(environment.DB)
x = twitter.MyClient()
bsky = blueSky.MyClient()
telegram = telegram_module.MyClient()


# MARK: Memory logger
def log_memory(tag="") -> None:
    process = psutil.Process(os.getpid())
    mem = process.memory_info().rss / (1024 * 1024)
    logger.info(f"[{tag}] RAM Usage: {mem:.2f} MB")


#MARK: Update
async def update(store: "Store", notify: bool = True ) -> None:
    '''
    Update a store with the latest data.

    Args:
        store: The store to update.
        notify: Whether to send a notification when new data is found.

    Returns:
        None.
    '''

    if store:
        try:
            logger.info("Updating store: %s", store.name)
            if await store.get():
                store.image_cdn = await discord.upload_image_to_cdn(store)
                Database.overwrite_deals(store.name, store.data)
                Database.add_image(store)
                if notify: 
                    await send_games_notification(store)
            else:
                logger.debug("No new games for %s", store.name)

            store.reset_scheduler()
    
        except Exception:
            logger.error("Failed to update store", extra={"_store_name":store.name})
            store.schedule_retry()
        
        finally:
            await store.close_session()

#MARK: Initialize
async def initialize() -> None:
    '''
    --- APP START / RESTART ---
    '''

    for store in modules:
        # If there's data for this store on the db get it
        if store.name in Database.saved_stores():
            logger.debug("Getting Data from DB for %s", store.name)
            store.data = Database.find(store.name)
            store.image = Database.get_image(store.name)
            store.image_cdn = Database.get_image(store.name, 'cdn')
            await store.create_checkout_url()

            # Then check if live data is different
            logger.debug("Checking if theres new data")
            await update(store)
        else:
            await update(store, notify=False)

#MARK: Send games notification
async def send_games_notification(store) -> None:
    '''
    Send games notifications
    '''
    log_memory('Before send social notification')

    # tweet about it...
    # if store.twitter_notification and x:
    #     tweet_url = x.tweet(store)
    #     await discord.dm_logs("Tweet", tweet_url)
    #     Database.update_social_followers(x.get_follower_count())

    # The other tweet about it...
    if store.bsky_notification and bsky:
        bsky_url = bsky.post(store)
        await discord.dm_logs("Bluesky", bsky_url)
        Database.update_social_followers(bsky.get_follower_count())

    # Telegram post
    if store.telegram_notification and telegram:
        telegram_result = await telegram.post(store)
        await discord.dm_logs("Telegram", telegram_result)
        Database.update_social_followers(await telegram.get_subscriber_count())

    log_memory('Before send discord notification')
    await discord.send_notifications(store)
    gc.collect()
    log_memory('Done with notification')

#MARK: Scheduler loop
async def scrape_scheduler() -> None:
    '''
    Schedules the scraping of stores, runs perpetually
    '''
    tasks = {asyncio.create_task(store.scheduler(), name=store.name) for store in modules}
    loop_counter = itertools.count(1)
    LOG_EVERY_N = 5

    while tasks:
        iteration = next(loop_counter)

        if iteration % LOG_EVERY_N == 0:
            log_memory('Before Scrape Loop')
            logger.info("Pending tasks: %s",', '.join(task.get_name() for task in asyncio.all_tasks() if not task.done()))
        
        finished, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)

        for task in finished:
            tasks.remove(task)
            
            store = task.result()
            await update(store)
            
            tasks.add(asyncio.create_task(store.scheduler(), name=store.name))
            logger.debug("Adding back in %s", task.get_name())

        # gc.collect()
        # try:
        #     libc = ctypes.CDLL("libc.so.6")
        #     libc.malloc_trim(0)
        # except Exception:
        #     logger.warning(f"malloc_trim not available")

        if iteration % LOG_EVERY_N == 0:
            log_memory('After Scrape Loop')

        if shutdown_flag_is_set:
            logger.info("Braking scrape_scheduler()")
            for task in tasks:
                task.cancel()
            break


#MARK: main
if __name__ == "__main__":
    log_memory('Start')

    if environment.DISCORD_BOT_TOKEN is None:
        logger.critical("DISCORD_BOT_TOKEN is not set! Exiting.")
        import sys
        sys.exit(1)

    loop = asyncio.new_event_loop()
    try:
        logger.info('Modules: %s', ', '.join(store.name for store in modules))

        asyncio.set_event_loop(loop)

        loop.create_task(discord.start(environment.DISCORD_BOT_TOKEN))
        loop.create_task(initialize())
        loop.create_task(scrape_scheduler())
        loop.run_forever()

    except KeyboardInterrupt as exit:
        logger.info("Caught keyboard interrupt. Canceling tasks...")
        shutdown_flag_is_set = True

    finally:
        logger.info("Exiting program.")
        loop.close()
