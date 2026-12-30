---
title: Integrations and sources
description: Connect outside systems once, with their credentials, and configure what they offer.
sidebar:
  order: 2
---

Besides its modules, a community keeps [integrations](/docs/concepts/#integration) and [resources](/docs/concepts/#resource): connections to outside systems, and values you configure once and use in several places. The console shows them on the pages under **Configuration**:

| Page | What it holds |
| --- | --- |
| [Integrations](#integrations) | The outside systems the community reads from, each set up once with its credentials, and what they offer |
| [Calculations](#sources) | Sources computed from what the community has, configured once and used by modules |
| [Modules](/docs/console/modules/) | What the community's API serves, built from its sources |

## Integrations

An integration connects your community to an outside system. You set it up once, with its credentials, and every source reading from that system uses it. Each source page in these docs says which integration it needs.

1. On the Integrations page, find the type you need, such as Entsoe, and click **Add**.
2. Give it a **name** — how sources refer to it; the type's name if left out — and, optionally, a description.
3. Fill in its settings, such as **Api Key**. A credential is entered once and never shown again; to change it later, type a new one.
4. Click **Create integration**.

Some integrations, such as Elia's open data or the demo data, need no settings.

Click an integration to open it. At the top, its status tells you whether it works:

| Status | What it means |
| --- | --- |
| Connected | The outside system accepted its settings. |
| Nothing to check | It needs no account, or can't be checked from here. |
| Failing | It can't be used with its settings. The reason is shown beside it. |

**Check again** checks it once more, for example after you changed its credentials.

Below the status, the page shows what the integration holds:

- **Resources**: the resources this integration's type provides ready-made. Click **Add all** to store them all, or **Add one by one** in the advanced fold. Once added, a resource can be used anywhere a source or tariff is asked.
- **What it offers**: the sources and community data this integration offers — such as a tariff, where the members list comes from, or an EvO setup — and what reads from them. Open one to configure it.

## Sources

The Calculations page holds sources computed from what the community has, such as day-ahead prices shared by a tariff and a directive, or a simultaneity calculated from energy balances. What an integration offers, including what is computed from it, is on that integration's page instead.

A source on this page can be used by several modules. It is fetched once, so the modules also share what it has cached.

1. On the Calculations page, find the type you need and click **Add**. A type the community has nothing to compute from is shown, but nothing of it can be added.
2. Give it a **name** and, optionally, a description.
3. Fill in the rest, as you would in a module's form, and click **Create resource**.

Or, while filling in a module, open the **⋮** menu of its source and choose **Save as resource**: what you filled in becomes a source on the Calculations page, and the module uses it.

## Using a resource

In a module's form, open the **⋮** menu of a field where a source or tariff fits and choose **Use a resource**, then pick it. **Specify a value** switches back to filling it in.

A source's **Integration** field is a dropdown of the community's integrations of that type. Left empty, it reads from the integration named after its type; pick another one to name it.

Changing a resource changes it for everything that uses it. A resource that is still in use can't be deleted; remove it from what uses it first.

:::tip
Some credentials are a whole block of JSON, such as the key for [EvO (Energie van Ons)](/docs/sources/evo/). Paste it as it is.
:::
