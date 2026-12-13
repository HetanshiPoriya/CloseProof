"""The Streamlit dashboard.

Five screens, as the design document asks: an overview of the last run,
the exception queue, a certificate view where every term links back to
its row, the learned rules with their backtest record, and the Q&A.

The dashboard reads the fact store directly rather than going through
the API, because it runs beside it and a second hop would only add a way
for the two to disagree. Like the API, it can show a number and say
where it came from; it cannot produce one.
"""
