from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from twiggy.api import explore, status
from twiggy.dataset import load_dataset
from twiggy.explore import Explorer
from twiggy.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Bad data stops the server from starting at all.
    settings = get_settings()
    app.state.dataset = load_dataset(settings.data_dir)
    app.state.explorer = Explorer(app.state.dataset, settings.travel_speed_kmh)
    yield


app = FastAPI(title="Twiggy Commerce API", version="0.1.0", lifespan=lifespan)
app.include_router(status.router)
app.include_router(explore.router)
