# 1C SKD report: Анализ товарных запасов

1. Create a report with a query dataset.
2. Aggregate sales and inventory separately to product + warehouse before joining. This prevents row multiplication.
3. Dataset dimensions: Период, Номенклатура, Склад, Категория.
4. Resources: КоличествоПродаж, Выручка, Себестоимость, ВаловаяПрибыль, Остаток.
5. Calculated field ВаловаяПрибыль = Выручка - Себестоимость.
6. Calculated field Маржа = (Выручка - Себестоимость) / Выручка; protect zero denominator.
7. Parameters: ДатаНачала, ДатаОкончания, Склад.
8. Grouping: Склад → Категория → Номенклатура; sort by Выручка descending.
9. Conditional appearance: red below reorder point, amber near reorder point, green above threshold.
10. Validate totals against standard 1C reports and confirm return handling.

Metadata object names are configuration-specific. Use actual accumulation registers and dimensions from the target infobase.
