from __future__ import annotations
import json
import streamlit as st
import pandas as pd
import plotly.express as px
from smartstock.config import DATA_DIR,DATABASE_URL
from smartstock.demo_data import generate_demo_data
from smartstock.etl import run_etl
from smartstock.kpi_catalog import KPI_CATALOG
from smartstock.operations import list_etl_run_summaries
from smartstock.procurement import build_procurement_plan
from smartstock.scenarios import run_procurement_scenarios
from smartstock.storage import get_engine,read_source_archive_manifest,read_table,upgrade_schema

st.set_page_config(page_title="SmartStock ERP",page_icon="📦",layout="wide")
st.title("SmartStock ERP Analytics")
st.caption("Демонстрационная аналитика запасов • ООО «Ромашка» • синтетические данные")
with st.sidebar:
    st.header("Управление данными")
    if st.button("Сгенерировать демоданные",use_container_width=True):
        generate_demo_data(DATA_DIR); st.success("Синтетические данные созданы")
    if st.button("Запустить ETL",use_container_width=True):
        if not (DATA_DIR/"sales.csv").exists(): generate_demo_data(DATA_DIR)
        st.session_state["etl_result"]=run_etl(DATA_DIR,DATABASE_URL); st.success("ETL завершен")
    st.caption("БД: "+("SQLite" if DATABASE_URL.startswith("sqlite") else "PostgreSQL"))
    active_view = st.radio("Раздел", ["Дашборд", "Сверка и методология"], index=0)
try:
    upgrade_schema(DATABASE_URL)
    engine=get_engine(DATABASE_URL)
    sales=read_table(engine,"sales"); products=read_table(engine,"products")
    inv=read_table(engine,"inventory"); abc=read_table(engine,"abc_xyz")
    replenishment=read_table(engine,"replenishment")
    economics=read_table(engine,"inventory_economics")
    inventory_priority=read_table(engine,"inventory_priority")
    supplier_terms=read_table(engine,"supplier_terms")
    open_purchase_orders=read_table(engine,"open_purchase_orders")
    stored_procurement_plan=read_table(engine,"procurement_plan")
    forecasts=read_table(engine,"demand_forecasts")
    evaluation=read_table(engine,"forecast_evaluation")
    latest_runs=list_etl_run_summaries(engine,limit=100)["runs"]
except Exception:
    st.info("Данные пока не загружены. Нажми «Сгенерировать демоданные», затем «Запустить ETL»."); st.stop()

if active_view == "Сверка и методология":
    st.header("Сверка ETL")
    st.caption("Баланс строится по обязательным сущностям: продажи, товары, склады и остатки. Закупочные файлы имеют отдельную сверку с принятыми/отклонёнными строками и причинами; в основной баланс они не входят.")

    latest_run = latest_runs[0] if latest_runs else None
    reconciliation_run = next(
        (run for run in latest_runs if run.get("reconciliation")),
        None,
    )
    if latest_run is None:
        st.info("ETL-запусков пока нет. Сгенерируй демоданные и запусти ETL.")
    else:
        st.caption(
            f"Последняя попытка ETL: {latest_run['status']} • "
            f"{latest_run['started_at']} • run_id: {latest_run['run_id']}"
        )

    if reconciliation_run is None:
        st.warning("Подробная сверка пока не сохранена. Запусти ETL на версии с миграцией 0017 и дождись этапа проверки источников.")
    else:
        reconciliation = reconciliation_run["reconciliation"]
        if isinstance(reconciliation, str):
            try:
                reconciliation = json.loads(reconciliation)
            except json.JSONDecodeError:
                reconciliation = None

        st.caption(
            f"Баланс из запуска: {reconciliation_run['status']} • "
            f"{reconciliation_run['started_at']} • run_id: {reconciliation_run['run_id']}"
        )
        if latest_run and latest_run["run_id"] != reconciliation_run["run_id"]:
            st.info("Последняя попытка не дошла до этапа сверки; ниже показан последний запуск, в котором баланс был рассчитан.")

        if not reconciliation:
            st.warning("Сохранённый снимок сверки не удалось прочитать.")
        else:
            totals = reconciliation["summary"]
            if totals["balanced"]:
                st.success("Баланс сходится: источник = принято + отклонено.")
            else:
                st.error(
                    f"Баланс не сходится: осталось неучтённых строк — "
                    f"{totals['unaccounted_rows']:,}."
                )

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Строк источника", f"{totals['source_rows']:,}")
            m2.metric("Принято", f"{totals['accepted_rows']:,}")
            m3.metric("Отклонено", f"{totals['rejected_rows']:,}")
            m4.metric("Не распределено", f"{totals['unaccounted_rows']:,}")

            entity_labels = {
                "sales": "Продажи",
                "products": "Товары",
                "warehouses": "Склады",
                "inventory": "Остатки",
            }
            entity_rows = []
            for key, row in reconciliation.get("entities", {}).items():
                entity_rows.append({
                    "Источник": entity_labels.get(key, key),
                    "Получено": row["source_rows"],
                    "Принято": row["accepted_rows"],
                    "Отклонено проверкой": row["validation_rejected_rows"],
                    "Отклонено по ссылкам": row["reference_rejected_rows"],
                    "Всего отклонено": row["rejected_rows"],
                    "Не учтено": row["unaccounted_rows"],
                    "Баланс": "OK" if row["balanced"] else "Ошибка",
                })
            st.subheader("Баланс по сущностям")
            st.dataframe(pd.DataFrame(entity_rows), use_container_width=True, hide_index=True)

            optional_inputs = reconciliation.get("optional_inputs", {})
            if optional_inputs:
                st.subheader("Дополнительные закупочные файлы")
                reason_labels = {
                    "missing_supplier_id": "не указан поставщик",
                    "missing_product_id": "не указан товар",
                    "invalid_min_order_qty": "некорректный MOQ",
                    "negative_min_order_qty": "отрицательный MOQ",
                    "invalid_pack_multiple": "кратность упаковки должна быть положительным целым",
                    "invalid_unit_cost": "некорректная цена",
                    "negative_unit_cost": "отрицательная цена",
                    "invalid_lead_time_days": "некорректный срок поставки",
                    "negative_lead_time_days": "отрицательный срок поставки",
                    "invalid_active_flag": "некорректный признак активности",
                    "duplicate_supplier_product_key": "повтор пары поставщик/товар",
                    "missing_purchase_order_id": "не указан номер заказа",
                    "missing_warehouse_id": "не указан склад",
                    "invalid_line_number": "некорректный номер строки",
                    "invalid_ordered_qty": "некорректное заказанное количество",
                    "negative_ordered_qty": "отрицательное заказанное количество",
                    "invalid_received_qty": "некорректное принятое количество",
                    "negative_received_qty": "отрицательное принятое количество",
                    "received_exceeds_ordered": "принято больше, чем заказано",
                    "invalid_expected_receipt_date": "некорректная дата поступления",
                    "invalid_order_status": "неизвестный статус заказа",
                    "duplicate_purchase_order_line": "повтор строки заказа",
                }
                optional_rows = []
                for filename, row in optional_inputs.items():
                    reasons = row.get("rejected_by_reason", {})
                    reason_text = "; ".join(
                        f"{reason_labels.get(code, code)}: {count}"
                        for code, count in sorted(reasons.items())
                    ) or "—"
                    optional_rows.append({
                        "Файл": filename,
                        "Получено строк": row.get("source_rows", row.get("rows_read", 0)),
                        "Принято": row.get("accepted_rows", "—"),
                        "Отклонено": row.get("validation_rejected_rows", "—"),
                        "Не учтено": row.get("unaccounted_rows", "—"),
                        "Причины отклонений": reason_text,
                        "В основном балансе": "Нет",
                    })
                st.dataframe(pd.DataFrame(optional_rows), use_container_width=True, hide_index=True)
                st.caption(
                    "Закупочные файлы сверяются отдельно и не входят в баланс четырёх обязательных сущностей. "
                    "В снимке сохраняются количества строк по кодам причин, но не значения ячеек; исходные байты "
                    "остаются в неизменяемом архиве партии."
                )

    st.divider()
    st.header("Методология KPI")
    st.caption("Формулы ниже соответствуют расчётам в Python-модулях проекта. Допущения и ограничения указаны рядом.")
    kpi_frame = pd.DataFrame(KPI_CATALOG)
    st.dataframe(
        kpi_frame,
        use_container_width=True,
        hide_index=True,
        column_config={
            "category": st.column_config.TextColumn("Раздел"),
            "name": st.column_config.TextColumn("Показатель"),
            "formula": st.column_config.TextColumn("Формула", width="large"),
            "scope": st.column_config.TextColumn("Область расчёта", width="large"),
            "notes": st.column_config.TextColumn("Оговорки", width="large"),
        },
    )
    st.stop()

if sales.empty:
    st.warning("Нет строк продаж для отображения."); st.stop()
sales["date"]=pd.to_datetime(sales["date"])
min_date,max_date=sales["date"].min().date(),sales["date"].max().date()
period=st.date_input("Период",value=(min_date,max_date),min_value=min_date,max_value=max_date)
if not isinstance(period,tuple) or len(period)!=2:
    st.info("Выбери начало и конец периода."); st.stop()
start,end=period
warehouse_options=["Все склады"]+sorted(sales["warehouse_id"].dropna().astype(str).unique().tolist())
selected_warehouse=st.selectbox("Склад",warehouse_options)
filtered=sales[(sales["date"].dt.date>=start)&(sales["date"].dt.date<=end)]
if selected_warehouse!="Все склады":
    filtered=filtered[filtered["warehouse_id"].astype(str).eq(selected_warehouse)]
if filtered.empty:
    st.warning("За выбранный период продаж нет."); st.stop()
revenue=float(filtered["revenue"].sum()); profit=float(filtered["gross_profit"].sum())
margin=profit/revenue*100 if revenue else None
replenishment_view=replenishment.copy()
if selected_warehouse!="Все склады" and not replenishment_view.empty:
    replenishment_view=replenishment_view[replenishment_view["warehouse_id"].astype(str).eq(selected_warehouse)]
risk_count=int(replenishment_view["stockout_risk"].astype(bool).sum()) if not replenishment_view.empty else 0
economics_view=economics.copy()
if selected_warehouse!="Все склады" and not economics_view.empty:
    economics_view=economics_view[economics_view["warehouse_id"].astype(str).eq(selected_warehouse)]
c1,c2,c3,c4=st.columns(4)
c1.metric("Выручка, ₽",f"{revenue:,.0f}")
c2.metric("Валовая прибыль, ₽",f"{profit:,.0f}")
c3.metric("Валовая маржа",f"{margin:.1f}%" if margin is not None else "н/д")
c4.metric("Риск дефицита",f"{risk_count:,}")
left,right=st.columns(2)
with left:
    by_day=filtered.groupby(filtered["date"].dt.date,as_index=False)["revenue"].sum()
    st.subheader("Динамика выручки")
    st.plotly_chart(px.line(by_day,x="date",y="revenue",markers=True),use_container_width=True)
with right:
    st.subheader("Выручка по категориям")
    category=filtered.merge(products[["product_id","category"]],on="product_id",how="left").groupby("category",as_index=False)["revenue"].sum()
    st.plotly_chart(px.bar(category,x="category",y="revenue"),use_container_width=True)
st.subheader("ABC/XYZ-сегментация")
st.dataframe(abc.sort_values("revenue_net",ascending=False) if "revenue_net" in abc else abc,use_container_width=True,hide_index=True)
st.divider()
st.header("Экономика запасов")
if not economics_view.empty:
    e1,e2,e3,e4=st.columns(4)
    e1.metric("Запасы по себестоимости, ₽",f'{economics_view["inventory_value"].sum():,.0f}')
    e2.metric("Избыточные запасы, ₽",f'{economics_view["excess_stock_value"].sum():,.0f}')
    e3.metric("Дефицит до целевого уровня, ₽",f'{economics_view["shortage_value"].sum():,.0f}')
    e4.metric("Стоимость хранения в год, ₽",f'{economics_view["annual_holding_cost_estimate"].sum():,.0f}')
    top_excess=economics_view[economics_view["excess_stock_value"].gt(0)].nlargest(10,"excess_stock_value")
    if not top_excess.empty:
        st.subheader("Товары с наибольшим излишком")
        st.plotly_chart(px.bar(top_excess.sort_values("excess_stock_value"),x="excess_stock_value",y="product_name",color="warehouse_id",orientation="h",labels={"excess_stock_value":"Излишек, ₽","product_name":"Товар","warehouse_id":"Склад"}),use_container_width=True)
    st.dataframe(economics_view.sort_values("stockout_exposure_value",ascending=False),use_container_width=True,hide_index=True)
    st.caption("Целевой запас рассчитан на 30 дней спроса. Стоимость хранения — оценка по ставке 25% годовых. Экспозиция дефицита — прокси упущенной валовой маржи за 7 дней, а не фактический убыток.")
else:
    st.info("Нет данных для оценки экономики запасов.")

st.header("Коммерческий приоритет SKU")
priority_view=inventory_priority.copy()
if not priority_view.empty:
    if selected_warehouse!="Все склады":
        selected_ids=set(economics_view["product_id"].astype(str))
        priority_view=priority_view[priority_view["product_id"].astype(str).isin(selected_ids)]
    p1,p2,p3,p4=st.columns(4)
    for col,level in zip((p1,p2,p3,p4),("P1","P2","P3","P4")):
        col.metric(f"Приоритет {level}",int(priority_view["priority"].eq(level).sum()))
    st.dataframe(
        priority_view.sort_values(["priority","stockout_exposure_value"],ascending=[True,False]),
        use_container_width=True,hide_index=True,
        column_config={"priority":st.column_config.TextColumn("Приоритет"),"priority_reason":st.column_config.TextColumn("Почему",width="large")},
    )
    st.caption("Приоритет объединяет ABC по выручке и валовой прибыли, XYZ и экономику запасов. P1 — высокий коммерческий вклад при риске дефицита. Это очередь для проверки, не автоматический заказ.")
else:
    st.info("Приоритеты появятся после успешного ETL.")

st.divider()
st.header("План закупок")
st.caption("Предварительный расчет с учетом входящих поставок, условий поставщиков, MOQ, кратности упаковки и доступного бюджета.")
procurement_budget=st.number_input("Бюджет закупки, ₽",min_value=0.0,value=500000.0,step=10000.0)
try:
    procurement_view=build_procurement_plan(
        replenishment_view,supplier_terms,open_purchase_orders,inventory_priority,budget=procurement_budget
    )
    proposed=procurement_view[procurement_view["order_qty"].gt(0)]
    q1,q2,q3=st.columns(3)
    q1.metric("Строк к заказу",len(proposed))
    q2.metric("Сумма предложения, ₽",f'{proposed["order_value"].sum():,.0f}')
    q3.metric("Заблокировано бюджетом",int(procurement_view["budget_status"].eq("BUDGET_BLOCKED").sum()))
    st.dataframe(
        procurement_view,
        use_container_width=True,hide_index=True,
        column_config={
            "budget_status":st.column_config.TextColumn("Статус"),
            "decision_reason":st.column_config.TextColumn("Обоснование",width="large"),
            "order_value":st.column_config.NumberColumn("Сумма, ₽",format="%.2f"),
            "unit_cost":st.column_config.NumberColumn("Цена, ₽",format="%.2f"),
        },
    )
    st.caption("Бюджет распределяется по P1→P4 и экспозиции дефицита. Строка не уменьшается ниже MOQ/кратности: если целиком не помещается в остаток бюджета, заказ блокируется.")
except ValueError as exc:
    st.error(f"Не удалось построить план закупок: {exc}")

with st.expander("Стресс-сценарии закупки",expanded=False):
    scenario_view=run_procurement_scenarios(
        replenishment_view,supplier_terms,open_purchase_orders,inventory_priority,budget=procurement_budget
    )
    st.dataframe(
        scenario_view,
        use_container_width=True,hide_index=True,
        column_config={
            "unconstrained_order_value":st.column_config.NumberColumn("Потребность без лимита, ₽",format="%.2f"),
            "budgeted_order_value":st.column_config.NumberColumn("В пределах бюджета, ₽",format="%.2f"),
        },
    )
    st.caption("Сценарии моделируют рост спроса, увеличение срока поставки и изменение закупочной цены. Это what-if оценка, а не прогноз вероятности событий.")

st.subheader("Рекомендации по пополнению")
if not replenishment_view.empty:
    st.dataframe(replenishment_view[replenishment_view["stockout_risk"].astype(bool)],use_container_width=True,hide_index=True)
    st.caption("Точка заказа рассчитана по среднему дневному спросу, сроку поставки и страховому запасу.")
else: st.info("Нет данных для расчета пополнения.")

st.divider()
st.header("Прогноз спроса")
st.caption("Ежедневный прогноз на 14 дней. Сравниваются наивные модели, скользящее среднее, недельная сезонность, Croston и SBA для прерывистого спроса.")
if forecasts.empty:
    st.info("Для прогноза пока недостаточно истории. Требуется минимум 28 дневных наблюдений и история для backtesting.")
else:
    forecasts["date"]=pd.to_datetime(forecasts["date"])
    forecast_products=sorted(forecasts["product_id"].unique())
    selected_product=st.selectbox("Товар для прогноза",forecast_products)
    product_forecast=forecasts[forecasts["product_id"].eq(selected_product)].sort_values("date")
    actual=sales[
        sales["product_id"].eq(selected_product)
        & sales.get("operation_type",pd.Series("SALE",index=sales.index)).eq("SALE")
    ].copy()
    actual_daily=actual.groupby(actual["date"].dt.normalize(),as_index=False)["quantity"].sum()
    actual_daily=actual_daily.rename(columns={"date":"ds","quantity":"Факт"})
    predicted=product_forecast.rename(columns={"date":"ds","forecast_quantity":"Прогноз"})
    chart=pd.concat([
        actual_daily[["ds","Факт"]].assign(Тип="Факт").rename(columns={"Факт":"Количество"}),
        predicted[["ds","Прогноз"]].assign(Тип="Прогноз").rename(columns={"Прогноз":"Количество"}),
    ],ignore_index=True)
    st.plotly_chart(px.line(chart,x="ds",y="Количество",color="Тип",markers=True),use_container_width=True)
    chosen_model=str(product_forecast["model"].iloc[0])
    validation_wape=float(product_forecast["validation_wape"].iloc[0])
    m1,m2,m3=st.columns(3)
    m1.metric("Выбранная модель",chosen_model)
    m2.metric("WAPE на проверке",f"{validation_wape:.1%}" if pd.notna(validation_wape) else "н/д")
    m3.metric("Прогноз на 14 дней",f'{product_forecast["forecast_quantity"].sum():.1f} шт.')
    st.dataframe(product_forecast,use_container_width=True,hide_index=True)
    st.subheader("Сравнение моделей")
    product_scores=evaluation[evaluation["product_id"].eq(selected_product)].sort_values("wape")
    st.dataframe(product_scores,use_container_width=True,hide_index=True)
    st.caption("WAPE = сумма абсолютных ошибок / сумма фактического спроса. Меньше — лучше. Это baseline-прогноз, а не гарантия будущих продаж.")

st.divider()
st.header("Историческая аналитика")
st.caption("Фильтры применяются ко всем историческим вкладкам. Выбирай период снимков, товар и склад.")

@st.cache_data(ttl=30, show_spinner=False)
def _load_history_view(database_url: str, view_name: str) -> pd.DataFrame:
    allowed_views = {
        "vw_inventory_snapshot_trends",
        "vw_star_fact_procurement_history",
        "vw_forecast_vintage_accuracy",
        "vw_forecast_vintage_vs_actual",
    }
    if view_name not in allowed_views:
        raise ValueError("Unknown historical view")
    history_engine = get_engine(database_url)
    try:
        with history_engine.connect() as connection:
            return pd.read_sql(f'SELECT * FROM "{view_name}"', connection)
    finally:
        history_engine.dispose()

try:
    stock_history = _load_history_view(DATABASE_URL, "vw_inventory_snapshot_trends")
    procurement_history = _load_history_view(DATABASE_URL, "vw_star_fact_procurement_history")
    vintage_accuracy = _load_history_view(DATABASE_URL, "vw_forecast_vintage_accuracy")
    vintage_detail = _load_history_view(DATABASE_URL, "vw_forecast_vintage_vs_actual")
except Exception as exc:
    stock_history = procurement_history = vintage_accuracy = vintage_detail = pd.DataFrame()
    st.warning(f"Исторические витрины пока недоступны: {exc}")

history_frames = [
    frame for frame in (stock_history, procurement_history, vintage_detail)
    if not frame.empty and "snapshot_date" in frame.columns
]
if history_frames:
    all_snapshot_dates = pd.concat(
        [pd.to_datetime(frame["snapshot_date"], errors="coerce").dropna() for frame in history_frames],
        ignore_index=True,
    )
else:
    all_snapshot_dates = pd.Series(dtype="datetime64[ns]")

selected_history_product = "Все товары"
if all_snapshot_dates.empty:
    st.info("Исторические снимки появятся после накопления нескольких успешных ETL-запусков.")
    history_start = history_end = None
else:
    history_min = all_snapshot_dates.min().date()
    history_max = all_snapshot_dates.max().date()
    history_filter_cols = st.columns([2, 2, 2])
    with history_filter_cols[0]:
        history_period = st.date_input(
            "Период снимков",
            value=(history_min, history_max),
            min_value=history_min,
            max_value=history_max,
            key="historical_snapshot_period",
        )
    with history_filter_cols[1]:
        product_ids = set()
        for frame in history_frames:
            if "product_id" in frame.columns:
                product_ids.update(frame["product_id"].dropna().astype(str).unique())
        history_products = ["Все товары"] + sorted(product_ids)
        selected_history_product = st.selectbox(
            "Товар",
            history_products,
            key="historical_product_filter",
        )
    with history_filter_cols[2]:
        st.caption("Склад")
        st.write(selected_warehouse)
    if isinstance(history_period, tuple) and len(history_period) == 2:
        history_start, history_end = history_period
    else:
        history_start, history_end = history_min, history_max

def _filter_history(frame: pd.DataFrame, date_column: str = "snapshot_date") -> pd.DataFrame:
    result = frame.copy()
    if result.empty:
        return result
    if date_column in result.columns and history_start is not None:
        dates = pd.to_datetime(result[date_column], errors="coerce").dt.date
        result = result[dates.between(history_start, history_end)]
    if selected_history_product != "Все товары" and "product_id" in result.columns:
        result = result[result["product_id"].astype(str).eq(selected_history_product)]
    if selected_warehouse != "Все склады" and "warehouse_id" in result.columns:
        result = result[result["warehouse_id"].astype(str).eq(selected_warehouse)]
    return result

stock_history_view = _filter_history(stock_history)
procurement_history_view = _filter_history(procurement_history)
vintage_detail_view = _filter_history(vintage_detail)

hist_tab_stock, hist_tab_procurement, hist_tab_forecast = st.tabs(
    ["Запасы", "Закупки", "Точность прогноза"]
)

with hist_tab_stock:
    if stock_history_view.empty:
        st.info("По выбранным фильтрам снимков запасов нет.")
    else:
        stock_history_view["snapshot_date"] = pd.to_datetime(stock_history_view["snapshot_date"])
        stock_trend = stock_history_view.groupby("snapshot_date", as_index=False).agg(
            stock_units=("stock_quantity", "sum"),
            stock_value=("inventory_value", "sum"),
        ).sort_values("snapshot_date")
        s1, s2, s3 = st.columns(3)
        s1.metric("Дат снимков", int(stock_trend["snapshot_date"].nunique()))
        s2.metric("Стоимость последнего снимка", f'{stock_trend["stock_value"].iloc[-1]:,.0f} ₽')
        value_delta = (
            float(stock_trend["stock_value"].iloc[-1] - stock_trend["stock_value"].iloc[-2])
            if len(stock_trend) > 1 else None
        )
        s3.metric("Изменение к прошлому снимку", f"{value_delta:+,.0f} ₽" if value_delta is not None else "н/д")
        stock_chart = stock_trend.melt(
            id_vars="snapshot_date", value_vars=["stock_units", "stock_value"],
            var_name="Показатель", value_name="Значение",
        )
        st.plotly_chart(
            px.line(stock_chart, x="snapshot_date", y="Значение", color="Показатель", markers=True),
            use_container_width=True,
        )
        st.caption("Стоимость рассчитана как количество на снимке × учетная цена. Между снимками показывается изменение по доступным датам, без ежедневной интерполяции.")
        st.subheader("Изменения по SKU и складам")
        st.dataframe(
            stock_history_view.sort_values(["snapshot_date", "product_id", "warehouse_id"], ascending=[False, True, True]),
            use_container_width=True, hide_index=True,
        )

with hist_tab_procurement:
    if procurement_history_view.empty:
        st.info("По выбранным фильтрам исторических закупочных решений нет.")
    else:
        procurement_history_view["snapshot_date"] = pd.to_datetime(procurement_history_view["snapshot_date"])
        procurement_trend = procurement_history_view.groupby("snapshot_date", as_index=False).agg(
            order_value=("order_value", "sum"),
            order_qty=("order_qty", "sum"),
            order_lines=("order_qty", lambda values: int(values.gt(0).sum())),
            budget_blocked=("budget_status", lambda values: int(values.eq("BUDGET_BLOCKED").sum())),
        ).sort_values("snapshot_date")
        p1, p2, p3 = st.columns(3)
        p1.metric("Сумма последнего плана", f'{procurement_trend["order_value"].iloc[-1]:,.0f} ₽')
        p2.metric("Единиц к заказу", f'{procurement_trend["order_qty"].iloc[-1]:,.0f}')
        p3.metric("Заблокировано бюджетом", int(procurement_trend["budget_blocked"].iloc[-1]))
        st.plotly_chart(
            px.bar(procurement_trend, x="snapshot_date", y="order_value", labels={"snapshot_date": "Снимок", "order_value": "Сумма, ₽"}),
            use_container_width=True,
        )
        st.subheader("История решений по поставкам")
        st.dataframe(
            procurement_history_view.sort_values(["snapshot_date", "priority", "order_value"], ascending=[False, True, False]),
            use_container_width=True, hide_index=True,
            column_config={
                "order_value": st.column_config.NumberColumn("Сумма, ₽", format="%.2f"),
                "budget_remaining": st.column_config.NumberColumn("Остаток бюджета, ₽", format="%.2f"),
                "decision_reason": st.column_config.TextColumn("Обоснование", width="large"),
            },
        )
        st.caption("Архив решений на дату ETL, а не история фактически размещенных заказов или подтвержденных поставок.")

with hist_tab_forecast:
    if vintage_detail_view.empty:
        st.info("По выбранным фильтрам архив прогнозов пуст.")
    else:
        vintage_detail_view["snapshot_date"] = pd.to_datetime(vintage_detail_view["snapshot_date"])
        matured = vintage_detail_view[vintage_detail_view["actual_quantity"].notna()].copy()
        pending_count = int(vintage_detail_view["actual_quantity"].isna().sum())
        if not matured.empty:
            total_actual = float(matured["actual_quantity"].sum())
            total_error = float(matured["absolute_error"].sum())
            overall_wape = total_error / total_actual if total_actual else None
            f1, f2, f3 = st.columns(3)
            f1.metric("Проверено прогнозных дней", f'{len(matured):,}')
            f2.metric("Ожидают факта", f'{pending_count:,}')
            f3.metric("WAPE по выбранным данным", f"{overall_wape:.1%}" if overall_wape is not None else "н/д")
            daily_accuracy = matured.groupby("snapshot_date", as_index=False).agg(
                absolute_error=("absolute_error", "sum"),
                actual_units=("actual_quantity", "sum"),
            )
            daily_accuracy["wape"] = daily_accuracy["absolute_error"].div(
                daily_accuracy["actual_units"]
            ).where(daily_accuracy["actual_units"].ne(0))
            st.plotly_chart(
                px.line(daily_accuracy, x="snapshot_date", y="wape", markers=True,
                        labels={"snapshot_date": "Дата снимка прогноза", "wape": "WAPE"}),
                use_container_width=True,
            )
            st.subheader("Точность по горизонту и модели")
            matured["horizon_bucket"] = pd.cut(
                matured["lead_days"],
                bins=[0, 7, 14, float("inf")],
                labels=["D01-D07", "D08-D14", "D15_PLUS"],
                include_lowest=True,
            )
            horizon_accuracy = matured.groupby(
                ["model", "horizon_bucket"], observed=True, as_index=False
            ).agg(
                evaluated_days=("actual_quantity", "size"),
                actual_units=("actual_quantity", "sum"),
                absolute_error=("absolute_error", "sum"),
                forecast_units=("forecast_quantity", "sum"),
            )
            horizon_accuracy["wape"] = horizon_accuracy["absolute_error"].div(
                horizon_accuracy["actual_units"]
            ).where(horizon_accuracy["actual_units"].ne(0))
            st.dataframe(horizon_accuracy, use_container_width=True, hide_index=True)
            st.subheader("Созревшие прогнозы: факт против версии прогноза")
            display_cols = [
                "snapshot_date", "forecast_date", "product_id", "model", "lead_days",
                "forecast_quantity", "actual_quantity", "absolute_error", "absolute_percentage_error",
            ]
            st.dataframe(
                matured[display_cols].sort_values(["snapshot_date", "forecast_date"], ascending=[False, True]),
                use_container_width=True, hide_index=True,
            )
        else:
            st.info("Пока нет прогнозных дат, для которых загружен фактический спрос.")
        if pending_count:
            st.caption(f"{pending_count:,} строк прогноза пока не оцениваются: дата еще не покрыта загруженными продажами.")
        st.caption("Каждая версия прогноза сравнивается с фактом gross SALE demand. Будущие даты не считаются нулевым спросом.")

with st.expander("Архив исходных выгрузок", expanded=False):
    archive_manifest = read_source_archive_manifest(engine)
    archive_files = len(archive_manifest)
    archive_bytes = int(archive_manifest["size_bytes"].sum()) if archive_files else 0
    a1, a2 = st.columns(2)
    a1.metric("Файлов в архиве", f"{archive_files:,}")
    a2.metric("Объем архива", f"{archive_bytes / (1024 * 1024):.2f} МБ")
    if archive_files:
        st.dataframe(
            archive_manifest[["batch_id", "file_name", "size_bytes", "sha256", "archived_at"]],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.caption("Архив появится после первого успешного чтения исходных файлов.")

st.subheader("Качество данных")
rejects=read_table(engine,"quality_rejects")
st.metric("Отклоненные строки",len(rejects))
if not rejects.empty: st.dataframe(rejects,use_container_width=True,hide_index=True)

st.divider()
st.header("История ETL-запусков")
runs=read_table(engine,"etl_runs")
batches=read_table(engine,"source_batches")
checkpoints=read_table(engine,"source_checkpoints")
if runs.empty:
    st.info("История запусков пока пуста.")
else:
    runs["started_at"]=pd.to_datetime(runs["started_at"],errors="coerce")
    runs=runs.sort_values("started_at",ascending=False).head(10)
    st.dataframe(
        runs[["run_id","status","started_at","finished_at","source_name","source_watermark","source_batch_id","duplicate_delivery","source_rows","accepted_rows","rejected_rows","forecast_rows","procurement_rows","procurement_value","supplier_terms_rows","open_purchase_order_lines","procurement_budget_blocked_rows","error_message"]],
        use_container_width=True,
        hide_index=True,
    )
    duplicate_count=int(runs["duplicate_delivery"].fillna(0).astype(bool).sum())
    st.caption(f"Хеши SHA-256 исходных CSV сохраняются в реестре поставок. Точных повторных доставок среди последних 10 запусков: {duplicate_count}. Всего уникальных пакетов: {len(batches)}.")
if not checkpoints.empty:
    st.subheader("Контрольные точки источников")
    st.dataframe(checkpoints[["source_name","watermark_value","batch_id","etl_run_id","updated_at"]],use_container_width=True,hide_index=True)
