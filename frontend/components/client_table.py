import pandas as pd
import streamlit as st


def display_client_table(clients):
    st.subheader("Client Overview")

    if not clients:
        st.info("No clients available.")
        return None

    overview_df = pd.DataFrame([
        {
            "client_id": c["client_id"],
            "risk_level": c["risk_level"],
            "risk_asset": c["risk_asset"],
            "invested_value": c["invested_value"],
            "current_value": c["current_value"],
        }
        for c in clients
    ])

    st.caption(f"Total clients loaded: {len(overview_df)}")
    st.dataframe(overview_df, use_container_width=True, height=360)

    selected = st.selectbox(
        "Open Client Dashboard",
        options=overview_df["client_id"].tolist(),
        key="client_table_selected",
    )
    return selected
