# Data

| File | Source | Licence | In this repository |
|---|---|---|---|
| `raw/Balaji Fast Food Sales.txt` | [Restaurant Sales report](https://www.kaggle.com/datasets/rajatsurana979/fast-food-sales-report) by Kaggle user rajatsurana979 | [Apache 2.0](raw/LICENSE-APACHE-2.0.txt), as listed on Kaggle | Yes |
| `raw/indian_food.csv` | [Indian Food 101](https://www.kaggle.com/datasets/nehaprabhavalkar/indian-food-101) by Neha Prabhavalkar, Kaggle | "Data files © Original Authors" | **No** |

Indian Food 101 does not state a right to redistribute, so it is excluded. It fills a recipe catalogue that the
application and agents do not need. To load it, download the CSV from Kaggle under its terms, save it as
`data/raw/indian_food.csv` and run:

```sh
python -m app.ingest recipes
```

The restaurant's menu, orders, stock, stations and staff are synthetic and are created by the migrations.
[docs/phases.md](../docs/phases.md) describes data quality, units and expected totals.
