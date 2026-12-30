# COFY API

COFY API is an open-source modular framework for ingesting, standardising, storing, and computing energy-related data.

This package contains the runtime API and module system: the piece you need for route 1 in the
[root README](../../README.md), running a single energy community yourself. If you'd rather
start from a ready-made repo than from this package directly, see
[cofy-api-template](https://github.com/EnergieID/cofy-api-template).

## Install

```sh
pip install "cofy-api[all]"
```

COFY is modular — install only what you need via [extras](https://packaging.python.org/en/latest/specifications/dependency-specifiers/#extras).
Each module has an extra of its own name, and each integration providing data for those modules has one too, so
you only install the libraries of the sources you use. Example — the tariff module with ENTSO-E prices:

```sh
pip install "cofy-api[tariff,entsoe]"
```

| Module extras | Integration extras |
|---|---|
| `tariff`, `simultaneity`, `directive`, `billing`, `members` | `entsoe`, `energy-cost`, `energyid`, `evo`, `elia`, `ned`, `demo` |

## Quick start

Create an app.py file with a minimal COFY API:

```python
from cofy.api import CofyAPI
from cofy.integrations.entsoe import EntsoeDayAheadTariffSource, EntsoeIntegration
from cofy.modules.tariff import TariffModule

app = CofyAPI()
source = EntsoeDayAheadTariffSource(EntsoeIntegration("YOUR_ENTSOE_KEY"))
app.register_module(TariffModule(source=source, name="entsoe"))
```

Run it, with FastAPI's development server - `fastapi[standard]` brings it, COFY doesn't:

```sh
pip install "fastapi[standard]"
fastapi dev app.py
```

The API is now available at `http://127.0.0.1:8000` with interactive docs at `/docs`.

## Sources and families

Every timeseries source belongs to a family describing what it produces, and every field taking a source accepts
one family. A tariff module only takes tariffs, a directive only takes numeric values, and so on, so only valid
combinations can be configured.

```
TimeseriesSource
├── NumericSource           cofy.modules.timeseries
│   ├── TariffSource        cofy.modules.tariff
│   ├── NetVolumeSource     cofy.modules.simultaneity
│   └── RatioSource         cofy.modules.simultaneity
├── EnergyBalanceSource     cofy.modules.timeseries
├── DirectiveSeriesSource   cofy.modules.directive
└── BoundarySource          cofy.modules.directive
```

A source of your own subclasses the family it belongs to, and implements `_fetch_timeseries`:

```python
class MyTariffSourceSettings(TariffSourceSettings):
    type: Literal["my_price"] = "my_price"


class MyTariffSource(TariffSource, settings=MyTariffSourceSettings):
    async def _fetch_timeseries(self, start, end, resolution, **kwargs) -> Timeseries: ...
```

A source gives one `value` per timestamp. Its `unit` and `aggregation` describe that value; each family declares
them, so a source of your own usually inherits them (a `TariffSource` is in `EUR/MWh` and averages):

```python
class MyRatioSource(NumericSource, settings=MyRatioSourceSettings):
    unit = Unit.PERCENT
    aggregation = Aggregation.MEAN
```

A source giving more than one value per timestamp names its columns instead, each with its own unit and aggregation.
The JSON and CSV formats then have a field and a column per name, keyed by the name as is: a dot, as in
`take.total`, only groups related columns by name.

```python
    @property
    def columns(self) -> list[TimeseriesColumn]:
        return [
            TimeseriesColumn(name="take.total", description="All taken.", unit=Unit.KWH, aggregation=Aggregation.SUM),
            TimeseriesColumn(name="feed.total", description="All fed in.", unit=Unit.KWH, aggregation=Aggregation.SUM),
        ]
```

Use a `Unit` where one fits (`kWh`, `EUR/MWh`, `%`, ...): consumers map the known units reliably. A unit is not limited
to them, though: any other string, such as `"GJ"`, is passed on as is, for consumers to show as a label.

The aggregation tells a consumer how to resample the values: every value covers the interval from its timestamp to
the next one, so `sum` values add up into a longer interval, while `mean`, `min` and `max` values hold throughout
theirs. The columns are published as `x-columns` on the module's tag in the OpenAPI document, and in the `columns`
metadata of every response, so consumers know what the numbers mean without guessing.

A family of your own is an abstract subclass of the family it narrows, and a field accepting it is typed with its
union, which is published once every type is registered:

```python
class TemperatureSourceSettings(NumericSourceSettings):
    type: Literal["temperature_source"] = "temperature_source"


class TemperatureSource(NumericSource, settings=TemperatureSourceSettings, abstract=True): ...


if TYPE_CHECKING:
    AnyTemperatureSourceSettings = TemperatureSourceSettings


class HeatingModuleSettings(TimeseriesModuleSettings):
    type: Literal["heating"] = "heating"
    source: "AnyTemperatureSourceSettings"
```

Every family's union also accepts a reference to a source resource, so a field accepts one family: for sources of two
families that aren't nested, use their common ancestor.

## Caching

Any source can cache what it fetches, in memory and in aligned chunks of time, by giving it a `cache`:

```yaml
source:
  type: entsoe_day_ahead
  cache:
    max_age: PT15M  # defaults to how long the source says its data stays valid
```

From Python, pass `cache=CacheSettings(...)` to the source's constructor. A source implements `_fetch_timeseries`, and
takes `cache` and passes it on to `super().__init__`; the public `fetch_timeseries` serves from the cache when there is
one, and a source can override it to cache differently.

## Errors

Every failure is answered with an [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457) `application/problem+json`
document: a `title` and `detail` for a person, and a stable `code` for a client to act on.

| `code` | Status | Meaning |
|---|---|---|
| `validation-failed` | 422 | The request can't be served as asked; `errors` names the parts at fault |
| `not-found` | 404 | What was asked for doesn't exist |
| `not-authenticated` | 401 | A missing, invalid or expired token |
| `source-failed` | 502 | The source couldn't deliver its data; retrying later may help |
| `source-unauthorized` | 502 | The source's credentials don't give it access: refused, or unreadable |
| `internal-error` | 500 | Anything else |

A source raises `ValidationFailedError` for a request it can't serve, and nothing else: anything else it raises -
`response.raise_for_status()`, a timeout, a parse error - is a `source-failed`, or a `source-unauthorized` for a 401 or
403 from upstream, without showing its message. Raise `SourceError` with a message of your own to explain a failure
to the caller. No data for the requested range is an empty timeseries, not an error.

To answer an exception class your own way, pass a handler for it to the app, as FastAPI takes them; the others stay:

```python
app = CofyAPI(exception_handlers={SourceError: my_source_error_handler})
```

## Integrations and secrets

An integration is a connection to an outside system - an ENTSO-E account, EvO's service - configured once in a
community's `integrations`, with the credentials it needs. A source reads from the integration of its type named after
that type, unless its `integration` names another. One needing no settings, such as `elia`, is listed all the same.

```yaml
integrations:
  - type: entsoe
    api_key: { value: my-entsoe-api-key }
  - type: entsoe
    name: entsoe-test
    description: The key of our test account.
    api_key: { value: another-entsoe-api-key }
  - type: elia

modules:
  - type: tariff
    name: prices
    source: { type: entsoe_day_ahead }
  - type: tariff
    name: test-prices
    source: { type: entsoe_day_ahead, integration: { name: entsoe-test } }
  - type: timeseries
    name: solar
    source: { type: elia_solar_forecast }
```

A credential is a secret, given as its `value` or `encrypted` with `encrypt_secret(value, public_key)` for a key pair
from `generate_keypair()`. It is decrypted while the API is built, with the private key given in the validation context:
`CofyAPI.create(settings, context={DECRYPTION_KEY: private_key})`. The management API stores every secret encrypted, and
reports it only by its id, as `{stored: <id>}`, which keeps it when sent back.

An integration of your own subclasses `Integration`, and a source reads from it through an `integration` field. A field
typed `Secret` is built with the secret's value:

```python
class MyIntegrationSettings(IntegrationSettings):
    type: Literal["my"] = "my"
    api_key: Secret = Field(description="An API key for my service.")


class MyIntegration(Integration, settings=MyIntegrationSettings):
    def __init__(self, api_key: str): ...


class MyTariffSourceSettings(TariffSourceSettings):
    type: Literal["my_price"] = "my_price"
    integration: IntegrationRef[MyIntegrationSettings] = integration_field("The integration to read prices with.")


class MyTariffSource(TariffSource, settings=MyTariffSourceSettings):
    def __init__(self, integration: MyIntegration, cache: CacheSettings | None = None): ...
```

The management API checks whether an integration works with its `check()`, which raises a `SourceError` when it can't
be used with its settings.

### Ready-made resources

An integration type can declare resources it provides ready-made, listed on its page in the console and added from
there as ordinary resources of the community, stored under `<integration>-<name>` so two instances of one type never
collide:

```python
class MyIntegration(Integration, settings=MyIntegrationSettings):
    resource_templates = (
        ResourceTemplate(
            type="source",
            name="prices",
            value={"type": "my_price"},
            description="Day-ahead prices, ready to reference.",
        ),
    )
```

A template's `value` is prefilled settings. A reference in it to a sibling template is declared in the template's
`reads` and materialized first when missing; its `integration` reference is filled in with the instance. A package
owning source types another package's integration provides extends the list with
`MyIntegration.add_resource_templates(...)`.

### Required integrations

When an integration's settings reference what another integration provides, the type declares it on its settings
class, and the management API creates the required integration automatically while it is missing and needs no
configuration of its own:

```python
class MyIntegrationSettings(IntegrationSettings):
    type: Literal["my"] = "my"
    api_key: Secret = Field(description="An API key for my service.")
    requires: ClassVar[Requirements] = (EnergyCostIntegration,)
```

One that needs configuration of its own is left to the person configuring the community, and deleting a provided
integration while another references it is refused. (Annotate `requires` with the `Requirements` alias from
`cofy.api`, not the inline `tuple[type[Integration], ...]`: the settings class's own `type` field shadows the
builtin where pydantic evaluates the annotation, which breaks the inline form.)

## Resources

A value used in several places - a source, a tariff - can be configured once as a named resource and referenced by name
wherever one of its kind fits. A referenced source is built once, so every module referencing it shares its cache.

```yaml
resources:
  - type: source
    name: day_ahead
    value: { type: entsoe_day_ahead, cache: {} }

modules:
  - type: tariff
    name: prices
    source: { type: resource, name: day_ahead }
```

A reference to a source resource fits wherever the source it holds would - every family's union accepts one, as
above. Energy-cost tariffs accept references too, and a field of your own taking a kind that isn't a family union
opts in with `Annotated[..., Referable("<kind>")]`.

## Authentication

Protect the API with bearer-token authentication:

```python
from os import environ

from cofy.api import CofyAPI, TokenAuth, TokenInfo

app = CofyAPI(auth=TokenAuth([TokenInfo(name="admin", key=environ["COFY_API_TOKEN"])]))
```

Or in settings:

```yaml
auth:
  type: token
  tokens:
    - name: admin
      description: Our admin app
      key: ${COFY_API_TOKEN}
      expires: 2027-01-01T00:00:00Z  # optional
```

A token is given as its `key`, or as its `hash` to keep the key itself out of the settings; when both are given, the
hash is used. Generate a strong key and its hash with:

```sh
python -c "from cofy.api import generate_key, hash_key; key = generate_key(); print(key, hash_key(key))"
```

Clients authenticate via header (`Authorization: Bearer <key>`) or query parameter (`?token=<key>`).


## Development

We use [astral](https://docs.astral.sh/) python tooling for our development environment.
We use [poethepoet](https://poethepoet.natn.io) to define some essential tasks.
The demo run task is also available as vscode execution task, making it easy to run and debug the demo application from within vscode.

### Install/update dependencies:
First install [uv](https://docs.astral.sh/uv/) if you don't have it yet.

Then install/update dependencies:
```sh
uv sync
```

Install [poethepoet](https://poethepoet.natn.io) and [pre-commit](https://pre-commit.com/)
```sh
uv tool install poethepoet
uv tool install pre-commit
```

Activate [pre-commit](https://pre-commit.com/) hooks that enforce code style on every commit:
```sh
pre-commit install
```

### Tests and linting

```sh
uv sync --group dev
poe test
poe lint
poe format
poe check
```
