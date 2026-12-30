---
title: Sources
description: Where modules get their data from, and how to configure, share and cache a source.
sidebar:
  label: Overview
  order: 0
---

A [source](/docs/concepts/#source) is where a module gets its data from. Each source provides one kind of data, and each module only takes sources of the kind it serves.

## Which source fits which module

| Source | Data | Fits | Install |
| --- | --- | --- | --- |
| [`entsoe_day_ahead`](/docs/sources/entsoe/) | Day-ahead electricity prices | `tariff`, `directive` | `entsoe` |
| [`energy_cost`](/docs/sources/energy-cost/) | Prices from your own tariff | `tariff`, `directive` | `energy-cost` |
| [`energyid_dataset`](/docs/sources/energyid/) | Any dataset of an EnergyID record | `timeseries`, `directive` | `energyid` |
| [`evo_forecast`, `evo_allocation`](/docs/sources/evo/) | Forecast or measured energy balance of a connection, from EvO | `simultaneity` source | `evo` |
| [`elia_solar_forecast`](/docs/sources/elia/) | Solar forecast of a Belgian region | `timeseries`, `directive` | `elia` |
| [`ned_production_forecast`](/docs/sources/ned/) | Production forecast of Dutch installations | `timeseries`, `directive` | `ned` |
| [`simultaneity`](/docs/modules/simultaneity/#the-simultaneity-source) | Simultaneity, from net volumes | `simultaneity`, `directive` | `simultaneity` |
| [`directive`](/docs/modules/directive/#fixed-boundaries-the-directive-source), [`dynamic_boundary_directive`](/docs/modules/directive/#boundaries-that-change-the-dynamic_boundary_directive-source) | Directive steps | `directive` | `directive` |
| [`demo_*`](/docs/sources/demo/) | Generated data of every kind | every module | `demo` |

"Install" is the extra to add: `pip install "cofy-api[tariff,entsoe]"`, for example. Every source also fits the [`timeseries`](/docs/modules/timeseries/) module, which serves any series as it is.

## Integrations and credentials

Most sources read from an [integration](/docs/concepts/#integration): the outside system they connect to, with its credentials held on it. List the integration once, under `integrations`:

```yaml
integrations:
  - type: entsoe
    api_key: { value: your-key }

modules:
  - type: tariff
    name: day-ahead
    source:
      type: entsoe_day_ahead
      country_code: BE
```

| Integration | Settings | Sources |
| --- | --- | --- |
| `entsoe` | `api_key` | [`entsoe_day_ahead`](/docs/sources/entsoe/) |
| `energyid` | `api_key` | [`energyid_dataset`](/docs/sources/energyid/) |
| `ned` | `api_key` | [`ned_production_forecast`](/docs/sources/ned/) |
| `evo` | `credentials` | [`evo_forecast`, `evo_allocation`](/docs/sources/evo/) |
| `elia` | none | [`elia_solar_forecast`](/docs/sources/elia/) |
| `energy_cost` | none | [`energy_cost`](/docs/sources/energy-cost/) |
| `demo` | none | [`demo_*`](/docs/sources/demo/) |

List every integration a source uses, even one without settings, such as Elia: `- type: elia`. A source reads from the integration named after its type; its `integration` field only needs to name another one, such as a second ENTSO-E account: `integration: { name: entsoe-test }`.

Credentials are [secrets](/docs/concepts/#secret), held by the integration itself: `{ value: ... }`, or `{ encrypted: ... }` to keep the value out of the file. In the console, fill them in on the integration's page; a settings file can keep them out of the file entirely with `${VARIABLES}`, filled in by the app loading it — see [the settings file](/docs/self-host/settings-file/#integrations).

Some integrations offer more than sources to read from: ready-made resources to add in one click, and community data such as a tariff or the community's EvO setup, configured on the integration's own page.

## Sharing a source

A source configured once as a [resource](/docs/concepts/#resource) can be used by several modules. It is fetched once, so they share one cache:

```yaml
integrations:
  - type: entsoe
    api_key: { value: your-key }

resources:
  - type: source
    name: entsoe_be
    value:
      type: entsoe_day_ahead
      country_code: BE
      cache: {}

modules:
  - type: tariff
    name: entsoe
    source: { type: resource, name: entsoe_be }
  - type: directive
    name: prices
    source:
      type: directive
      source: { type: resource, name: entsoe_be }
      boundaries: [0, 10, 25, 50]
      reverse: true
```

## Caching

Without a `cache`, a source fetches its data again for every request. Give it a `cache` to keep what it fetched in memory:

| Field | What it is |
| --- | --- |
| `max_age` | How long fetched data stays valid, as an ISO 8601 duration such as `PT15M`. The source's own if left out. |
| `chunk_size` | The blocks of time fetched and kept together. A day, `P1D`, if left out. |
| `max_chunks` | How many blocks to keep, dropping the least recently used first. 1024 if left out. |

`cache: {}` uses all defaults. That only works for sources that say how long their data stays valid, such as ENTSO-E, Elia and NED; each source page says so. For the others, give a `max_age`.

If fetching fresh data fails while older data is still in the cache, the older data is served rather than an error.
