from dotenv import load_dotenv
from logging.config import dictConfig
import json
import logging, traceback
import os
import sys


load_dotenv(override=True)
DEBUG = (os.getenv('DEBUG', 'True').lower() == 'true')

DISCORD_DEV_GUILD = os.getenv('DISCORD_DEV_GUILD')
DISCORD_ADMIN_ACC = os.getenv('DISCORD_ADMIN_ACC')
NOTIFICATION_BATCH_SIZE = os.getenv('NOTIFICATION_BATCH_SIZE')

if DEBUG:
    print('\x1b[6;30;42m' + "---::-DEBUG-::---" + '\x1b[0m')
    DISCORD_BOT_TOKEN = os.getenv('DISCORD_TOKEN_TEST')
    DEVELOPMENT = True
    DB = '_dev'
    loggerlevel = 'DEBUG'
else:
    print('\x1b[37;41m' + "---::-PRODUCTION-::---" + '\x1b[0m')
    DISCORD_BOT_TOKEN = os.getenv('DISCORD_TOKEN_LIVE')
    DEVELOPMENT = False
    DB = ''
    loggerlevel = 'INFO'
    X_API_KEY = os.getenv('X_API_KEY')
    X_API_SECRET = os.getenv('X_API_SECRET')
    X_ACCESS_TOKEN = os.getenv('X_ACCESS_TOKEN')
    X_ACCESS_TOKEN_SECRET = os.getenv('X_ACCESS_TOKEN_SECRET')
    BSKY_USER = os.getenv('BSKY_USER')
    BSKY_PASSWORD = os.getenv('BSKY_PASSWORD')
    TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
    TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')


class CustomFormatter(logging.Formatter):

    COLORS = {
        logging.DEBUG: "\033[32m",      # Dark green
        logging.INFO: "\x1b[38;21m",    # grey
        logging.WARNING: "\033[33m",    # Yellow
        logging.ERROR: "\033[31m",      # Red
        logging.CRITICAL: "\033[41m",   # Red background
    }
    RESET = "\033[0m"

    def format(self, record) -> str:
        log_color = self.COLORS.get(record.levelno, self.RESET)

        log_record = {
            "message": record.getMessage(),
            "level": record.levelname,
            "time": self.formatTime(record, datefmt='%Y-%m-%d %H:%M:%S'),
            "name": record.name
        }

        # Automatically add traceback for errors or critical logs
        if record.levelno >= logging.WARNING: 
            log_record['file'] = f'{record.pathname} :{record.lineno}'

            if sys.exc_info()[0] is not None:
                log_record["traceback"] = str(traceback.format_exc())
                log_record["exception_type"] = str(sys.exc_info()[0])
                log_record["exception_message"] = str(sys.exc_info()[1])
            else:
                log_record["traceback"] = 'No traceback available'

        # Add any extra fields
        for key, value in record.__dict__.items():
            if key.startswith("_"):
                log_record[key[1:]] = str(value)

        json_log = json.dumps(log_record)
        return f"{log_color}{json_log}{self.RESET}" if DEBUG else json_log


class DiscordRateLimitFilter(logging.Filter):
    def __init__(self) -> None:
        super().__init__()
        self.count = 0

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if message.startswith("We are being rate limited."):
            self.count += 1
            return False
        if message.startswith("Global rate limit has been hit."):
            return False
        return True

    def take_count(self) -> int:
        count = self.count
        self.count = 0
        return count

config = {
    'version':1,
    'disable_existing_loggers':False,
    'formatters': {
        'custom': {
            '()': CustomFormatter,
        }
    },
    'handlers': {
        'console': {
            'level': 'DEBUG',
            'formatter': 'custom',
            'class': 'logging.StreamHandler',
            'stream': 'ext://sys.stdout'
        },
        'console2': {
            'level': 'WARNING',
            'formatter': 'custom',
            'class': 'logging.StreamHandler',
            'stream': 'ext://sys.stdout'
        },
    },
    'loggers': {
        "bot": {
            'handlers': ['console'],
            'level':loggerlevel,
            'propagate' : False
        },
        "discord": {
            'handlers': ['console2'],
            'level':loggerlevel,
            'propagate' : False
        },
        "store": {
            'handlers': ['console'],
            'level':loggerlevel,
            'propagate' : False
        },
    }
}

dictConfig(config)

discord_rate_limit_filter = DiscordRateLimitFilter()
logging.getLogger("discord.http").addFilter(discord_rate_limit_filter)

def take_discord_rate_limit_count() -> int:
    return discord_rate_limit_filter.take_count()
