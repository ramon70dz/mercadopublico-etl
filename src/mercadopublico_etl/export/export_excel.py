import pandas as pd


def to_excel(df: pd.DataFrame, path: str) -> str:
    df.to_excel(path, index=False)
    return path
