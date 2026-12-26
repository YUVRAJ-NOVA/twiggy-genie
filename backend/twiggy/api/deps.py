"""Things every endpoint needs."""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncEngine

from twiggy.accounts import Door, DoorKeeper, NotSignedIn, Person
from twiggy.delivery import Point
from twiggy.kitchen import Counter, Kitchen
from twiggy.live import Bell


async def get_counter(request: Request) -> Counter:
    kitchen: Kitchen = request.app.state.kitchen
    return await kitchen.open()


def get_engine(request: Request) -> AsyncEngine:
    engine: AsyncEngine = request.app.state.engine
    return engine


OpenCounter = Annotated[Counter, Depends(get_counter)]
Engine = Annotated[AsyncEngine, Depends(get_engine)]


def known_city(counter: OpenCounter, city: str) -> str:
    cities = counter.menu.cities
    if city not in cities:
        raise HTTPException(404, f"Twiggy is not in this city yet. Try: {', '.join(cities)}")
    return city


City = Annotated[str, Depends(known_city)]


LAT_LNG = r"^-?\d{1,3}(\.\d+)?,-?\d{1,3}(\.\d+)?$"


def get_home(
    counter: OpenCounter,
    city: City,
    twiggy_home: Annotated[
        str | None, Header(pattern=r"^-?\d{1,3}(\.\d+)?,-?\d{1,3}(\.\d+)?$")
    ] = None,
) -> Point | None:
    """Where the person lives. It comes in a header, because addresses end up in log files."""
    if twiggy_home is None:
        return None
    lat, lng = map(float, twiggy_home.split(","))
    home = Point(lat, lng)
    return home if counter.menu.is_in_reach(city, home) else None


Home = Annotated[Point | None, Depends(get_home)]

_bearer = HTTPBearer(auto_error=False)


async def get_person(
    request: Request, given: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Person:
    keeper: DoorKeeper = request.app.state.keeper
    try:
        if given is None:
            raise NotSignedIn
        return await keeper.let_in(given.credentials)
    except NotSignedIn:
        raise HTTPException(
            401, "Sign in first, or send a valid key.", {"WWW-Authenticate": "Bearer"}
        ) from None


SomePerson = Annotated[Person, Depends(get_person)]


async def get_friend(
    request: Request, given: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Person:
    """Someone at a party: with an account, or with the key that they got at the door."""
    keeper: DoorKeeper = request.app.state.keeper
    try:
        if given is None:
            raise NotSignedIn
        person = await keeper.let_in(given.credentials, guests=True)
    except NotSignedIn:
        raise HTTPException(401, "Open the link again.", {"WWW-Authenticate": "Bearer"}) from None
    if person.door is Door.KEY:
        raise HTTPException(403, "Friends choose on Twiggy's website.")
    return person


SomeFriend = Annotated[Person, Depends(get_friend)]


async def get_website_person(person: SomePerson) -> Person:
    """An AI assistant holds only a key, or a pass for the MCP server. It must never be able to
    change someone's allergies, or let in more assistants, even if a menu text tricks it into
    trying."""
    if person.door is not Door.WEBSITE:
        raise HTTPException(403, "This can only be changed on Twiggy's website.")
    return person


WebsitePerson = Annotated[Person, Depends(get_website_person)]


def get_bell(request: Request) -> Bell:
    bell: Bell = request.app.state.bell
    return bell


TheBell = Annotated[Bell, Depends(get_bell)]
