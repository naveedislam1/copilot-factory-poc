from typing import Annotated

from fastapi import Depends

from factory_poc.config import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]
