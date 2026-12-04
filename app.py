from __future__ import annotations
import streamlit as st
import pandas as pd
import plotly.express as px
from smartstock.config import DATA_DIR,DATABASE_URL
from smartstock.demo_data import generate_demo_data
from smartstock.etl import run_etl
from smartstock.storage import get_engine,read_table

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
try:
    engine=get_engine(DATABASE_URL)
    sales=read_table(engine,"sales"); products=read_table(engine,"products")
    inv=read_table(engine,"inventory"); abc=read_table(engine,"abc_xyz")
    replenishment=read_table(engine,"replenishment")
except Exception:
    st.info("Данные пока не загружены. Нажми «Сгенерировать демоданные», затем «Запустить ETL»."); st.stop()
if sales.empty:
    st.warning("Нет строк продаж для отображения."); st.stop()
sales["date"]=pd.to_datetime(sales["date"])
min_date,max_date=sales["date"].min().date(),sales["date"].max().date()
period=st.date_input("Период",value=(min_date,max_date),min_value=min_date,max_value=max_date)
if not isinstance(period,tuple) or len(period)!=2:
    st.info("Выбери начало и конец периода."); st.stop()
start,end=period
filtered=sales[(sales["date"].dt.date>=start)&(sales["date"].dt.date<=end)]
if filtered.empty:
    st.warning("За выбранный период продаж нет."); st.stop()
revenue=float(filtered["revenue"].sum()); profit=float(filtered["gross_profit"].sum())
margin=profit/revenue*100 if revenue else 0
risk_count=int(replenishment["stockout_risk"].astype(bool).sum()) if not replenishment.empty else 0
c1,c2,c3,c4=st.columns(4)
c1.metric("Выручка, ₽",f"{revenue:,.0f}")
c2.metric("Валовая прибыль, ₽",f"{profit:,.0f}")
c3.metric("Валовая маржа",f"{margin:.1f}%")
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
st.subheader("Рекомендации по пополнению")
if not replenishment.empty:
    st.dataframe(replenishment[replenishment["stockout_risk"].astype(bool)],use_container_width=True,hide_index=True)
    st.caption("Точка заказа рассчитана по среднему дневному спросу, сроку поставки и страховому запасу.")
else: st.info("Нет данных для расчета пополнения.")
st.subheader("Качество данных")
rejects=read_table(engine,"quality_rejects")
st.metric("Отклоненные строки",len(rejects))
if not rejects.empty: st.dataframe(rejects,use_container_width=True,hide_index=True)
