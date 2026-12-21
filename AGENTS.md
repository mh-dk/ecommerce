# ecommerce
## project architecture
this project is separated into modules — each module is a _part_ or a _feature_ of our project.
every module then is separeted into sections where each section is a specific functionality of definition of the module.
modules are designed to either be used by other modules or just a feature by them selfs *and* other modules. a module can NOT be designed to be just for its own.
a module in its nature, is just a file in src/ecommerce.
root directory is for things like configuration and base classes. features or shared tools should not be part of root.
#### sections
every models can ONLY have these files:
views.py -> routes or the entry to the module
service.py -> actual functionality of the module
models.py -> api response, database and logic(being used in service(s)) models
exceptions.py -> error objects
dependencies.py -> fastapi annotated dependencies
lib.py -> functionalities used only as tools
#### exceptions
everytime a service is rasing an exception that could be handeled or its not fetal and program braking, it has to raise an ServiceError (see src/ecommerce/exceptions.py — for actual uses, see exceptions.py anywhere else in the project).
## testing
unit tests live in tests/ and run against an in-memory sqlite database: `uv run pytest`.
there is no e2e or smoke testing against the dev database. dont need to write one.
## lint
this project uses ruff for linting and mypy for type checking. both have to pass without errors:
- `uv run --group lint ruff check .`
- `uv run --group lint mypy`

mypy is strict, except that annotations are optional. a function without a return annotation returns `Any` to mypy, so whatever comes out of it goes unchecked: annotate what you write — return types above all — instead of adding `# type: ignore` or loosening the config.
## caching
GET routes are cached in redis (`src/ecommerce/cache/`). it only stays correct as long as every write tells the cache what it touched, so:
- a new GET route goes on a router made with `APIRouter(route_class=cache.CachedRoute)` and is marked `@cache.page(...)` under the `@router.get`. give it the groups its response is built from (`cache.models.Groups`), and `private=True` when the response is the caller's own.
- a write that changes what a cached response is built from calls `cache.service.invalidate(session, <groups>)` before the session commits. it takes effect on commit only. a new product or vendor also makes every search for its kind be made again (`searches=`), and a rating every search sorted by rating.
- a route that is money, or whose freshness no write can vouch for, is not marked.
- `cache.service.listing` and `rows` are how a listing is paginated: the search is kept, the rows of a page are read by their ids.
- `X-Cache` on a response and `GET /debug/cache` tell how the cache is doing. tests for it are in tests/test_cache_routes.py and tests/test_cache_service.py, with redis in memory (tests/conftest.py).
## notes
- performance is very important.
- use existing functions and classes as much as possible. change them even– if makes sense.
- keep the structure. create new modules or change already existing one's but keep the structure.
- try to avoid circular imports. if two modules are going to depend on each other, create a new module that implements things that are curcilar (see vendor_page).
- if for any reason you had to break the structure, explain why in comment in where you did it