---
title: Concepts
description: The handful of ideas everything else in COFY builds on.
---

A few words come back everywhere in COFY. This page explains them once, so the rest of the docs can use them.

## Community

A **community** is one energy community, or one supplier's setup. Each community gets its own **COFY API**: a web API that serves only that community's data.

## Module

A **module** is one thing a community's API can do. You switch on only the modules you need:

| Module | What it does |
| --- | --- |
| `members` | The community's members |
| `tariff` | Energy prices, as time series |
| `billing` | Calculates energy costs from meter data and a contract |
| `simultaneity` | How much consumption overlaps with local production, as time series |
| `directive` | A five-step signal, from `--` to `++`, telling members when to use energy |
| `timeseries` | Any other time series, such as a solar forecast |

Each module has [its own page](/docs/modules/).

## Integration

An **integration** is a connection to an outside system, such as ENTSO-E or EnergyID. It is configured once, with its credentials held on it, and shared by every source reading from it. Some integrations also offer ready-made resources and community data, such as a tariff or the community's EvO setup.

## Source

A **source** is where a module gets its data from, such as EnergyID meter data, ENTSO-E day-ahead prices, or Elia and NED solar forecasts. Most sources read from an [integration](#integration); others, such as simultaneity, are calculated from other sources. Each module only accepts sources that fit it: a tariff module only takes prices, for example. [Sources](/docs/sources/) lists them all.

## Format

A **format** is the shape a module serves its data in. Most modules can offer the same data in more than one format.

## Resource

A **resource** is a value configured once, under a name, and used in several places: a source that several modules share, or a tariff used by several sources. A shared source is fetched once, so every module using it shares its cache. Refer to a resource with `{ type: resource, name: ... }`. Integrations are not resources: they have their own list, and a source refers to one with its `integration` field.

## Secret

A **secret** is a credential, such as an API key. It is held by the integration that uses it, given as its value or in encrypted form. The management API never sends a secret's value back.
