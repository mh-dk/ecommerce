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
everytime a service is rasing an exception that could be handeled or its not fetal and program braking, it has to raise an ServiceError(see sec/ecommerce/exceptions.py). for examples, see exceptions.py anywhere else in the project.
## testing
unit tests live in tests/ and run against an in-memory sqlite database: `uv run pytest`.
there is no e2e or smoke testing against the dev database. dont need to write one.
## lint
this project uses ruff for linting and mypy for type checking. both have to pass without errors:
- `uv run --group lint ruff check .`
- `uv run --group lint mypy`

mypy is strict, except that annotations are optional. a function without a return annotation returns `Any` to mypy, so whatever comes out of it goes unchecked: annotate what you write — return types above all — instead of adding `# type: ignore` or loosening the config.
`src/ecommerce/fake.py` is left out of the type check: it is out of date and calls service functions that no longer exist.
## notes
performance is very important.