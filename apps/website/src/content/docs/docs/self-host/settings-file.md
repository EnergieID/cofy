---
title: The settings file
description: Everything a community's settings file can hold.
sidebar:
  order: 2
---

A community's settings describe its whole COFY API: its modules, its integrations, what they share, and who may call it. You write it yourself when you [run one community yourself](/docs/self-host/single-community/); in a hosted COFY, the [console](/docs/console/) writes it for you.

```yaml
type: cofy_api
title: Our community
description: Prices and production for the members of our community.

integrations:
  - type: entsoe
    api_key: { value: ${ENTSOE_API_KEY} }

resources:
  - type: source
    name: day_ahead
    value:
      type: entsoe_day_ahead
      country_code: BE
      cache: {}

modules:
  - type: tariff
    name: day-ahead
    source: { type: resource, name: day_ahead }
  - type: directive
    name: prices
    source:
      type: directive
      source: { type: resource, name: day_ahead }
      boundaries: [0, 10, 25, 50]
      reverse: true

auth:
  type: token
  tokens:
    - name: website
      hash: ${WEBSITE_TOKEN_HASH}
```

## Fields

| Field | What it is |
| --- | --- |
| `type` | Always `cofy_api`. Required. |
| `title` | The API's name, shown in its API docs. `COFY API` if left out. |
| `description` | What the API is for, shown in its API docs |
| `integrations` | The outside systems the sources read from, with their credentials; see [integrations](#integrations) |
| `resources` | Values used in several places; see [resources](#resources) |
| `modules` | The [modules](/docs/modules/) it serves |
| `auth` | Who may call it; see [tokens](#tokens). Anyone may, if left out. |
| `revision` | A number that goes up with every change. The API reports it at `/health`, and in its version, such as `0.9.0+12`. In a hosted COFY, the console keeps it for you. |

Every module, resource, integration and source has a `type`, which says what it is and which other fields it takes. Each module's and source's page lists them. The examples on those pages show a single module or source: add it to the `modules` list or `resources` list as one entry, starting with `- type:`.

## Integrations

An [integration](/docs/concepts/#integration) connects to an outside system, such as ENTSO-E. List every integration your sources read from, even one without settings, such as Elia:

```yaml
integrations:
  - type: entsoe
    api_key: { value: ${ENTSOE_API_KEY} }
  - type: elia
```

| Field | What it is |
| --- | --- |
| `type` | The integration, such as `entsoe`. Required. |
| `name` | How sources refer to it. The `type` if left out. |
| `description` | What it is for. Optional. |
| its settings | What the integration needs, such as `api_key`. Each [source](/docs/sources/) page lists its integration's settings. |

A source reads from the integration named after its type unless its `integration` field names another one: `integration: { name: entsoe-test }`.

Credentials are [secrets](/docs/concepts/#secret), held by the integration itself: `api_key: { value: ... }`, or `api_key: { encrypted: ... }` to keep the value out of the file.

To keep credentials out of the file entirely, the `app.py` of [run one community yourself](/docs/self-host/single-community/#3-load-it) fills in `${VARIABLES}` from the environment before reading the file. That is up to the code loading the file: COFY itself reads only YAML.

To keep the file safe to copy, store a secret encrypted instead of its `value`. Make a key pair once, and encrypt each value with its public key:

```sh
python -c "from cofy.api import generate_keypair; print(*generate_keypair())"
python -c "from cofy.api import encrypt_secret; print(encrypt_secret('my-entsoe-api-key', '<public key>'))"
```

```yaml
integrations:
  - type: entsoe
    api_key: { encrypted: <the encrypted value> }
```

Only the private key decrypts it, so keep that out of the file, and hand it to COFY when it loads the file: `CofyAPI.create(settings, context={DECRYPTION_KEY: private_key})`, with `DECRYPTION_KEY` imported from `cofy.api`.

## Resources

A [resource](/docs/concepts/#resource) is a value configured once, under a name, and referred to wherever one of its kind fits: `{ type: resource, name: day_ahead }`.

| `type` | What `value` holds | Fits wherever |
| --- | --- | --- |
| `source` | A time series source | a source of the same kind fits |
| `member_source` | Where the members list comes from | the [members module](/docs/modules/members/) takes its source |
| `tariff` | A tariff, in [energy-cost's format](/docs/energy-cost/tariffs/) | a tariff fits, as in the [energy-cost source](/docs/sources/energy-cost/#sharing-a-tariff) |

A source used as a resource is built once: every module using it shares one connection and one cache.

The integrations a source reads from are not resources: they are listed under [`integrations`](#integrations), and a source refers to them with its `integration` field. See [sources](/docs/sources/#integrations-and-credentials).

## Tokens

With `auth`, every request needs a token, except `/health`:

```yaml
auth:
  type: token
  tokens:
    - name: website
      description: Our community's website
      hash: sha256:4c1d…
      expires: 2027-01-01T00:00:00Z
```

| Field | What it is |
| --- | --- |
| `name` | Which token this is. Letters, digits, `-` and `_`; unique. |
| `description` | Who uses it. Optional. |
| `hash` | The hash of its key, so the key itself isn't in the file |
| `key` | The key itself, instead of its hash. Simpler, but anyone who can read the file can then use it. |
| `expires` | When it stops working. Optional. |

Generate a strong key and its hash with:

```sh
python -c "from cofy.api import generate_key, hash_key; key = generate_key(); print(key, hash_key(key))"
```

An app sends its key in a header, `Authorization: Bearer <key>`, or in the address, `?token=<key>`.

## Tariffs that follow an index

An [energy-cost tariff](/docs/energy-cost/tariffs/#price-per-mwh) that follows an index, such as the day-ahead price, needs that index registered by name before the settings are read. Add it to `app.py`, before `CofyAPI.create`:

```python
from energy_cost.index import CachedIndex, EntsoeDayAheadIndex, Index

Index.register(
    "Belpex15min",
    CachedIndex(EntsoeDayAheadIndex("BE", api_key=os.environ["ENTSOE_API_KEY"]), file_name="belpex15min"),
)
```

See [indexes](/docs/energy-cost/python/#indexes) for the kinds of index there are. A hosted COFY, run by the runner, can't register indexes yet ([#257](https://github.com/EnergieID/cofy/issues/257)).
