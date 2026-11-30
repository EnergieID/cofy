---
title: Integrations, sources and secrets
description: Connect outside systems once, configure sources several modules share, and keep credentials safe.
sidebar:
  order: 2
---

Besides its modules, a community keeps [resources](/docs/concepts/#resource): values you configure once and use in several places. The console shows them on three pages, under **Configuration**:

| Page | What it holds |
| --- | --- |
| [Integrations](#integrations) | The outside systems the community reads from, such as ENTSO-E or EnergyID, each with its credentials |
| [Sources](#sources) | Sources used by several modules, such as day-ahead prices for both a tariff and a directive |
| [Community data](#community-data) | What the community keeps itself, such as its tariffs or where its members list comes from |

## Integrations

An [integration](/docs/concepts/#integration) connects your community to an outside system. You set it up once, with its credentials, and every source reading from that system uses it. Each source page in these docs says which integration it needs.

1. On the Integrations page, click **Add integration**.
2. Choose its **type**, such as Entsoe, give it a **name** and, optionally, a description.
3. Fill in its credentials, such as **Api Key**: choose one of your community's [secrets](#secrets), or create a **new secret** on the spot.
4. Click **Create resource**.

Some integrations, such as Elia's open data or the demo data, need no settings.

Click an integration to open it. At the top, its status tells you whether it works:

| Status | What it means |
| --- | --- |
| Connected | The outside system accepted its settings. |
| Nothing to check | It needs no account, or can't be checked from here. |
| Failing | It can't be used with its settings. The reason is shown beside it. |

**Check again** checks it once more, for example after you changed its secret. Below the status, the page lists the sources reading from the integration, and **Add source** adds one.

## Sources

A [source](/docs/concepts/#source) on the Sources page can be used by several modules. It is fetched once, so the modules also share what it has cached.

1. On the Sources page, click **Add source**.
2. Choose its **type**, such as Entsoe Day Ahead, give it a **name** and, optionally, a description.
3. Under **Integration**, open the **⋮** menu, choose **Use a resource** and pick the integration it reads from.
4. Fill in the rest, as you would in a module's form, and click **Create resource**.

Or, while filling in a module, open the **⋮** menu of its source and choose **Save as resource**: what you filled in becomes a source on the Sources page, and the module uses it.

## Community data

The Community data page holds everything else the community keeps:

| Kind | What it holds | Use it for |
| --- | --- | --- |
| `tariff` | A tariff, in [energy-cost's format](/docs/energy-cost/tariffs/) | A tariff served by a tariff module and also used elsewhere |
| `member_source` | Where the members list comes from | The [members module](/docs/modules/members/) |

Add one with **Add community data**, as you would a source.

## Using a resource

In a module's form, open the **⋮** menu of a field where an integration, source or tariff fits and choose **Use a resource**, then pick it. **Specify a value** switches back to filling it in.

Changing a resource changes it for everything that uses it. A resource that is still in use can't be deleted; remove it from what uses it first.

## Secrets

A [secret](/docs/concepts/#secret) is a credential, such as an API key or a password. You store it once, and integrations refer to it by name. You can create one while adding an integration, or on the Secrets page:

1. On the Secrets page, click **Add secret**.
2. Give it a **name**, such as `entsoe_key`, and, optionally, a description of what it is for.
3. Paste its **value** and click **Save**.

A secret's value is never shown again, not even to you. To change it, edit the secret on the Secrets page and enter the new value: every integration using it picks up the new value.

:::tip
Some credentials are a whole block of JSON, such as the key for [EvO (Energie van Ons)](/docs/sources/evo/). Paste it as it is.
:::
