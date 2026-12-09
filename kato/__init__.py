import logging
import sys
from os import environ

from kato.env_loader import load_env_file

# Populate os.environ from .env before anything reads configuration -- including
# the LOG_LEVEL check below, which runs at import time. See kato/env_loader.py.
load_env_file()

logger = logging.getLogger('kato')

# Set up logging if LOG_LEVEL is defined. Level names are matched in any case
# (info, Info, INFO); an unknown name falls back to INFO with a warning, rather
# than failing the import of every kato module.
if 'LOG_LEVEL' in environ:
    _level_name = environ['LOG_LEVEL'].strip().upper()
    _level = logging.getLevelName(_level_name)
    if not isinstance(_level, int):
        logging.getLogger('kato').warning(
            "LOG_LEVEL=%r is not a logging level; using INFO", environ['LOG_LEVEL'])
        _level = logging.INFO
    logger.setLevel(_level)
    logger.info('logging initiated')
    formatter = '[%(asctime)s.%(msecs)06d] [%(relativeCreated)6d] [pid|%(process)d] [tid|%(thread)d] [%(levelname)s] [%(name)s] [%(filename)s] [%(funcName)s] [line|%(lineno)d] %(message)s'
    logging.basicConfig(
        stream=sys.stderr,
        format=formatter,
        datefmt='%a %b %d %Y %H:%M:%S')

# Version info
__version__ = '8.1.0'
