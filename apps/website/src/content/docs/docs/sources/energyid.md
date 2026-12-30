---
title: EnergyID datasets
description: Any dataset of an EnergyID record, as a time series.
sidebar:
  label: EnergyID
  order: 3
---

The `energyid_dataset` source provides any dataset of an [EnergyID](https://www.energyid.eu/) record, such as `energyProduction`, `energyUse` or `energyBalance`, as a time series.

Install: `pip install "cofy-api[timeseries,energyid]"`

Fits: [`timeseries`](/docs/modules/timeseries/) and [`directive`](/docs/modules/directive/).

## Settings

| Field | What it is |
| --- | --- |
| `integration` | The `energyid` [integration](/docs/sources/#integrations-and-credentials), below. Left out, the source uses the integration named `energyid`. |
| `record_id` | The EnergyID record. Required. |
| `dataset` | The EnergyID dataset to fetch, picked from a list: `energyProduction`, `energyUse`, `energyBalance`, `energyGridInjection`, and the rest. See [EnergyID's API documentation](https://api.energyid.eu/docs.html#api-data) for what each holds. Required. |
| `cache` | How to [cache](/docs/sources/#caching) the data. Optional; give it a `max_age`. |

### Integration

The `energyid` integration connects to EnergyID. List it once, with your API key; every `energyid_dataset` source then reads from it:

| Field | What it is |
| --- | --- |
| `api_key` | An EnergyID API key with access to the records to read. Required. |

## What you get

- The dataset's values in the unit EnergyID keeps them in, normally kWh for energy datasets.
- Resolutions `PT5M`, `PT15M`, `PT1H`, `P1D`, `P7D`, `P1M` and `P1Y`. Without a `resolution`, you get 5 minutes.
- Data is requested from EnergyID per day, so ask for whole days.

## Example

```yaml
type: energyid_dataset
record_id: your-record-id
dataset: energyProduction
cache: { max_age: PT15M }
```
