import re
import requests
import pandas as pd
from datetime import datetime, timedelta, date
import streamlit as st

# ==========================================
# 1. ページ基本設定 ＆ 太字表示CSS
# ==========================================
st.set_page_config(
    page_title="入荷リスト 日付・入荷数入力（App 48）",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.markdown(
    """
    <style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    .stApp { background-color: #F8FAFC; }
    [data-testid="stDataFrame"],
    [data-testid="stDataFrame"] div,
    [data-testid="stDataFrame"] span,
    [data-testid="stDataFrame"] th,
    [data-testid="stDataFrame"] td,
    [data-testid="stDataFrame"] input {
        font-weight: 700 !important;
        font-size: 13px !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ==========================================
# 2. 認証チェック（?auth=1 で自動バイパス）
# ==========================================
query_params = st.query_params
auto_auth = query_params.get("auth", "")

if "authenticated" not in st.session_state:
    st.session_state["authenticated"] = False

if auto_auth == "1":
    st.session_state["authenticated"] = True

if not st.session_state["authenticated"]:
    st.subheader("🔒 ログイン認証が必要です")
    correct_password = st.secrets.get("APP_PASSWORD", "gbook")
    entered_password = st.text_input("パスワードを入力してください", type="password")
    if st.button("ログイン", type="primary"):
        if entered_password == correct_password:
            st.session_state["authenticated"] = True
            st.success("✨ ログインに成功しました！")
            st.rerun()
        else:
            st.error("❌ パスワードが間違っています。")
    st.stop()

# ==========================================
# 3. @pocket 接続設定（Secrets読み込み）
# ==========================================
if "POCKET_API_KEY" in st.secrets:
    POCKET_API_KEY = st.secrets["POCKET_API_KEY"]
elif "pocket" in st.secrets:
    POCKET_API_KEY = st.secrets["pocket"].get("api_key", "")
else:
    POCKET_API_KEY = ""

if "POCKET_BASE_URL" in st.secrets:
    POCKET_BASE_URL = st.secrets["POCKET_BASE_URL"]
elif "pocket" in st.secrets:
    POCKET_BASE_URL = st.secrets["pocket"].get("base_url", "https://app070.at-pocket.com/arkf05_bb")
else:
    POCKET_BASE_URL = "https://app070.at-pocket.com/arkf05_bb"

POCKET_BASE_URL = str(POCKET_BASE_URL).rstrip("/")
APP_ID = 48

if not POCKET_API_KEY:
    st.sidebar.error("⚠️ Secretsに `POCKET_API_KEY` が設定されていません。")
else:
    st.sidebar.success("🔑 APIキー読込完了")

if st.sidebar.button("🚪 ログアウト"):
    st.session_state["authenticated"] = False
    st.rerun()

# ==========================================
# 4. ユーティリティ関数（日付変換・文字列整形）
# ==========================================
def clean_val(val):
    if val is None:
        return ""
    if isinstance(val, (list, dict)):
        return ""
    try:
        if pd.isna(val):
            return ""
    except Exception:
        pass
    s = str(val).strip()
    if s.lower() in ["none", "nan", "nat", "null"]:
        return ""
    return s


def _resolve_year_for_month(month: int, ref_date: date | None = None) -> int:
    base = ref_date or date.today()
    year = base.year
    if base.month >= 11 and month <= 3:
        year += 1
    elif base.month <= 2 and month >= 11:
        year -= 1
    return year


def parse_short_date(val, ref_date: date | None = None) -> tuple[date | None, str | None]:
    if val is None:
        return None, None
    if isinstance(val, datetime):
        return val.date(), None
    if isinstance(val, date):
        return val, None

    s = clean_val(val)
    if not s:
        return None, None

    zen_to_han = str.maketrans("０１２３４５６７８９／－．", "0123456789/-.")
    s = s.translate(zen_to_han).strip()

    m_ymd = re.match(r"^(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})$", s)
    if m_ymd:
        y, mo, d = int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3))
        try:
            return date(y, mo, d), None
        except ValueError:
            return None, f"不正な日付です: '{s}'"

    if re.match(r"^\d{8}$", s):
        y, mo, d = int(s[:4]), int(s[4:6]), int(s[6:8])
        try:
            return date(y, mo, d), None
        except ValueError:
            return None, f"不正な日付です: '{s}'"

    m_md = re.match(r"^(\d{1,2})[/\-.](\d{1,2})$", s)
    if m_md:
        mo, d = int(m_md.group(1)), int(m_md.group(2))
        y = _resolve_year_for_month(mo, ref_date)
        try:
            return date(y, mo, d), None
        except ValueError:
            return None, f"不正な月日です: '{s}'"

    if re.match(r"^\d{3,4}$", s):
        if len(s) == 3:
            mo, d = int(s[0]), int(s[1:])
        else:
            mo, d = int(s[:2]), int(s[2:])
        y = _resolve_year_for_month(mo, ref_date)
        try:
            return date(y, mo, d), None
        except ValueError:
            return None, f"不正な短縮日付です: '{s}'（MM/DDを確認してください）"

    return None, f"日付形式を認識できません: '{s}'（例: 1126, 125, 11/26）"


def format_mmdd(val) -> str:
    d, _ = parse_short_date(val)
    return d.strftime("%m/%d") if d else ""


def date_to_api_str(val) -> str:
    d, _ = parse_short_date(val)
    return d.strftime("%Y-%m-%d") if d else ""


def format_qty_display(val) -> str:
    s = clean_val(val)
    if not s:
        return ""
    zen_to_han = str.maketrans("０１２３４５６７８９，", "0123456789,")
    cleaned = s.translate(zen_to_han).replace(",", "").strip()
    if re.fullmatch(r"[+-]?\d+", cleaned):
        return f"{int(cleaned):,}"
    return s


def qty_to_api_str(val) -> str:
    s = clean_val(val)
    if not s:
        return ""
    zen_to_han = str.maketrans("０１２３４５６７８９，", "0123456789,")
    cleaned = s.translate(zen_to_han).replace(",", "").strip()
    if re.fullmatch(r"[+-]?\d+", cleaned):
        return str(int(cleaned))
    return s


def _noki_sort_key(rec: dict) -> tuple[int, str, str]:
    raw = clean_val(rec.get("field-46", ""))
    d, _ = parse_short_date(raw)
    order_no = clean_val(rec.get("field-2", ""))
    if d:
        return (0, d.strftime("%Y-%m-%d"), order_no)
    return (1, "9999-12-31", order_no)


# ==========================================
# 5. @pocket API 取得・更新関数
# ==========================================
def fetch_arrival_records(start_date=None, end_date=None, customer_filter="", date_field="field-46"):
    url = f"{POCKET_BASE_URL}/api/apps/{APP_ID}/records"
    headers = {"X-At-Pocket-API-Key": POCKET_API_KEY, "Accept": "application/json"}

    query_parts = []
    if start_date and end_date:
        s_str = start_date.strftime("%Y-%m-%d")
        e_str = end_date.strftime("%Y-%m-%d")
        query_parts.append(f'{date_field} >= "{s_str}" and {date_field} <= "{e_str}"')

    cust_clean = str(customer_filter or "").strip()
    if cust_clean:
        safe_cust = cust_clean.replace('"', '\\"')
        query_parts.append(f'field-11 like "{safe_cust}"')

    all_records = []
    offset = 0
    limit = 500

    try:
        while True:
            params = {
                "sort": "field-46",
                "limit": limit,
                "offset": offset,
            }
            if query_parts:
                params["query"] = " and ".join(query_parts)

            response = requests.get(url, headers=headers, params=params, timeout=25)
            if response.status_code != 200:
                st.error(f"❌ APIエラー ({response.status_code}): {response.text[:300]}")
                break

            result = response.json()
            batch = result.get("records", result.get("Data", result.get("Records", [])))
            if not batch:
                break

            for item in batch:
                if not isinstance(item, dict):
                    continue
                rec_body = item.get("record", {})
                if not isinstance(rec_body, dict):
                    rec_body = {}
                merged = {**item, **rec_body}
                rec_id = str(
                    item.get("Id") or item.get("recordId") or rec_body.get("Id") or rec_body.get("recordId") or ""
                ).strip()
                merged["_recordId"] = rec_id
                all_records.append(merged)

            if len(batch) < limit:
                break
            offset += limit
            if offset >= 2000:
                break

    except Exception as e:
        st.error(f"🚨 通信例外エラー: {e}")

    filtered = []
    s_str = start_date.strftime("%Y-%m-%d") if start_date else ""
    e_str = end_date.strftime("%Y-%m-%d") if end_date else ""

    for r in all_records:
        if cust_clean:
            cust_val = clean_val(r.get("field-11", ""))
            if cust_clean not in cust_val:
                continue

        if start_date and end_date and date_field in ("field-46", "field-1"):
            raw_d = clean_val(r.get(date_field, ""))
            if raw_d:
                d10 = raw_d.replace("/", "-")[:10]
                if len(d10) == 10 and not (s_str <= d10 <= e_str):
                    continue

        filtered.append(r)

    filtered.sort(key=_noki_sort_key)
    return filtered


def update_pocket_record(record_id: str, update_record_dict: dict) -> tuple[bool, str]:
    if not record_id:
        return False, "レコードIDが取得できません"
    url = f"{POCKET_BASE_URL}/api/apps/{APP_ID}/records/{record_id}"
    headers = {
        "X-At-Pocket-API-Key": POCKET_API_KEY,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    payload = {
        "apiVersion": 1.1,
        "record": update_record_dict,
    }
    try:
        resp = requests.put(url, headers=headers, json=payload, timeout=25)
        if resp.status_code in (200, 204):
            return True, "成功"
        return False, f"HTTP {resp.status_code}: {resp.text[:250]}"
    except Exception as e:
        return False, str(e)


# ==========================================
# 6. 明細フラット化（台割 field-42）＆ 差分保存ロジック
# ==========================================
def build_arrival_rows(records: list[dict], only_empty_arrival: bool = True) -> pd.DataFrame:
    sorted_records = sorted(records, key=_noki_sort_key)
    rows = []

    for r_idx, rec in enumerate(sorted_records):
        rec_id = clean_val(rec.get("_recordId", ""))
        detail_url = (
            f"{POCKET_BASE_URL}/apps/{APP_ID}/records/{rec_id}/detail"
            if rec_id else f"{POCKET_BASE_URL}/apps/{APP_ID}/"
        )
        noki_sort_str = _noki_sort_key(rec)[1]
        noki_mmdd = format_mmdd(rec.get("field-46", ""))
        order_no = clean_val(rec.get("field-2", ""))
        customer = clean_val(rec.get("field-11", ""))
        t1 = clean_val(rec.get("field-16", ""))
        t2 = clean_val(rec.get("field-17", ""))
        book_title = f"{t1} {t2}".strip() if (t1 and t2) else (t1 or t2)

        sub_42 = rec.get("field-42", [])
        if not isinstance(sub_42, list):
            continue

        for s_idx, item in enumerate(sub_42):
            if not isinstance(item, dict):
                continue
            s_rec = item.get("record", item)
            if not isinstance(s_rec, dict):
                s_rec = {}

            sub_id = str(
                item.get("Id") or item.get("recordSubId") or item.get("recordId")
                or s_rec.get("Id") or s_rec.get("recordSubId") or ""
            ).strip()

            no_val = clean_val(s_rec.get("field-42_1", ""))
            if not no_val:
                no_val = str(s_idx + 1)

            shumoku = clean_val(s_rec.get("field-42_2", ""))
            page_val = clean_val(s_rec.get("field-42_3", ""))
            dai_val = clean_val(s_rec.get("field-42_4", ""))
            nyuka_yotei = format_mmdd(s_rec.get("field-42_12", ""))
            hannyu_bi = format_mmdd(s_rec.get("field-42_7", ""))
            nyuka_suu = format_qty_display(s_rec.get("field-42_14", ""))
            gaichusaki = clean_val(s_rec.get("field-42_10", ""))

            if not any([s_rec.get("field-42_2"), s_rec.get("field-42_3"), s_rec.get("field-42_4"),
                        s_rec.get("field-42_10"), s_rec.get("field-42_12"), s_rec.get("field-42_7"),
                        s_rec.get("field-42_14")]):
                continue

            if only_empty_arrival and hannyu_bi != "":
                continue

            row_key = f"{rec_id or f'r{r_idx}'}__{sub_id or f's{s_idx}'}"
            rows.append({
                "_row_key": row_key,
                "_recordId": rec_id,
                "_sub_idx": s_idx,
                "_sub_id": sub_id,
                "_noki_sort": noki_sort_str,
                "明細": detail_url,
                "納期": noki_mmdd,
                "受注番号": order_no,
                "得意先名": customer,
                "書名": book_title,
                "NO": no_val,
                "種目": shumoku,
                "頁数": page_val,
                "台数": dai_val,
                "入荷予定日": nyuka_yotei,
                "搬入日": hannyu_bi,
                "入荷数": nyuka_suu,
                "外注先": gaichusaki,
            })

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values(by=["_noki_sort", "受注番号", "_sub_idx"], ascending=[True, True, True]).reset_index(drop=True)
    return df


def apply_arrival_diff_save(edited_df: pd.DataFrame, raw_records: list[dict]):
    base_df = st.session_state.get("arrival_df_baseline", pd.DataFrame())
    if base_df.empty or edited_df.empty:
        st.info("ℹ️ 保存対象の変更はありません。")
        return

    validation_errors = []
    parsed_edits = {}

    for _, erow in edited_df.iterrows():
        rkey = erow["_row_key"]
        ord_label = clean_val(erow.get("受注番号", "")) or rkey
        no_label = clean_val(erow.get("NO", ""))

        d_yotei, err_y = parse_short_date(erow.get("入荷予定日", ""))
        if err_y:
            validation_errors.append(f"受注 {ord_label} (NO:{no_label}) [入荷予定日]: {err_y}")

        d_hannyu, err_h = parse_short_date(erow.get("搬入日", ""))
        if err_h:
            validation_errors.append(f"受注 {ord_label} (NO:{no_label}) [搬入日]: {err_h}")

        qty_clean = qty_to_api_str(erow.get("入荷数", ""))

        parsed_edits[rkey] = {
            "nyuka_yotei_str": d_yotei.strftime("%m/%d") if d_yotei else "",
            "nyuka_yotei_api": d_yotei.strftime("%Y-%m-%d") if d_yotei else "",
            "hannyu_bi_str": d_hannyu.strftime("%m/%d") if d_hannyu else "",
            "hannyu_bi_api": d_hannyu.strftime("%Y-%m-%d") if d_hannyu else "",
            "nyuka_suu_str": format_qty_display(qty_clean),
            "nyuka_suu_api": qty_clean,
        }

    if validation_errors:
        st.error("❌ 入力エラーがあるため保存を中止しました。")
        for ve in validation_errors:
            st.warning(f"⚠️ {ve}")
        return

    base_map = {row["_row_key"]: row for _, row in base_df.iterrows()}
    changed_by_record = {}

    for _, erow in edited_df.iterrows():
        rkey = erow["_row_key"]
        brow = base_map.get(rkey)
        if brow is None:
            continue

        pe = parsed_edits[rkey]
        orig_yotei = clean_val(brow.get("入荷予定日", ""))
        orig_hannyu = clean_val(brow.get("搬入日", ""))
        orig_qty = qty_to_api_str(brow.get("入荷数", ""))

        if (
            orig_yotei != pe["nyuka_yotei_str"]
            or orig_hannyu != pe["hannyu_bi_str"]
            or orig_qty != pe["nyuka_suu_api"]
        ):
            rec_id = clean_val(brow.get("_recordId", ""))
            changed_by_record.setdefault(rec_id, []).append({
                "sub_idx": int(brow.get("_sub_idx", -1)),
                "sub_id": clean_val(brow.get("_sub_id", "")),
                "edit": pe,
            })

    if not changed_by_record:
        st.info("ℹ️ 変更された明細行はありません。")
        return

    rec_map = {clean_val(r.get("_recordId", "")): r for r in raw_records if clean_val(r.get("_recordId", ""))}

    success_rec_count = 0
    success_row_count = 0
    error_msgs = []

    with st.spinner(f"変更された {len(changed_by_record)} 受注レコードを @pocket へ保存中..."):
        for rec_id, row_changes in changed_by_record.items():
            if not rec_id or rec_id not in rec_map:
                error_msgs.append(f"レコードID '{rec_id}' の元データが見つかりません")
                continue

            orig_rec = rec_map[rec_id]
            orig_sub_42 = orig_rec.get("field-42", [])
            if not isinstance(orig_sub_42, list):
                orig_sub_42 = []

            by_idx = {c["sub_idx"]: c["edit"] for c in row_changes if c["sub_idx"] >= 0}
            by_sid = {c["sub_id"]: c["edit"] for c in row_changes if c["sub_id"]}

            new_sub_42 = []
            for s_i, item in enumerate(orig_sub_42):
                if not isinstance(item, dict):
                    continue
                s_rec = dict(item.get("record", {})) if isinstance(item.get("record", {}), dict) else {}
                sub_id = str(
                    item.get("Id") or item.get("recordSubId") or item.get("recordId")
                    or s_rec.get("Id") or s_rec.get("recordSubId") or ""
                ).strip()

                matched_edit = None
                if s_i in by_idx:
                    matched_edit = by_idx[s_i]
                elif sub_id and sub_id in by_sid:
                    matched_edit = by_sid[sub_id]

                if matched_edit is not None:
                    s_rec["field-42_12"] = matched_edit["nyuka_yotei_api"]
                    s_rec["field-42_7"] = matched_edit["hannyu_bi_api"]
                    s_rec["field-42_14"] = matched_edit["nyuka_suu_api"]

                new_item = {"record": s_rec}
                if sub_id:
                    new_item["Id"] = sub_id
                new_sub_42.append(new_item)

            put_payload = {
                "field-2": clean_val(orig_rec.get("field-2", "")),
                "field-42": new_sub_42,
            }

            ok, msg = update_pocket_record(rec_id, put_payload)
            if ok:
                success_rec_count += 1
                success_row_count += len(row_changes)
                orig_rec["field-42"] = new_sub_42
            else:
                error_msgs.append(f"受注 {clean_val(orig_rec.get('field-2', ''))} (ID:{rec_id}): {msg}")

    if success_rec_count > 0:
        st.success(f"✨ {success_rec_count} 受注（{success_row_count} 明細行）を @pocket へ保存しました！")
        new_base = edited_df.copy()
        for idx, erow in new_base.iterrows():
            pe = parsed_edits.get(erow["_row_key"])
            if pe:
                new_base.at[idx, "入荷予定日"] = pe["nyuka_yotei_str"]
                new_base.at[idx, "搬入日"] = pe["hannyu_bi_str"]
                new_base.at[idx, "入荷数"] = pe["nyuka_suu_str"]
        st.session_state["arrival_df_baseline"] = new_base.copy()
        st.session_state["arrival_df_current"] = new_base.copy()

    if error_msgs:
        for em in error_msgs:
            st.error(f"❌ {em}")


def _resolve_date_field(use_range: bool, choice_label: str) -> str:
    if not use_range:
        return "field-46"
    if "入荷予定日" in choice_label:
        return "field-42_12"
    if "受注日" in choice_label:
        return "field-1"
    return "field-46"


# ==========================================
# 7. サイドバー（得意先絞り込み・期間指定）
# ==========================================
today_d = date.today()
default_s = today_d
default_e = today_d + timedelta(days=31)

with st.sidebar:
    st.header("🔎 絞り込み検索")
    customer_input = st.text_input(
        "🏢 得意先名（field-11・部分一致）",
        value="",
        placeholder="例: 岩波 / ジーブック",
        key="cust_filter_input"
    )

    use_date_range = st.checkbox("📅 期間で絞り込む", value=True, key="use_date_range_cb")
    date_field_choice = st.radio(
        "期間基準項目",
        options=["納期（field-46）", "入荷予定日（field-42_12）", "受注日（field-1）"],
        index=0,
        disabled=not use_date_range,
        key="date_field_radio"
    )

    start_d = st.date_input("開始日", value=default_s, disabled=not use_date_range, key="start_d_inp")
    end_d = st.date_input("終了日", value=default_e, disabled=not use_date_range, key="end_d_inp")

    only_empty_cb = st.checkbox("📭 搬入日（field-42_7）が空の明細のみ表示", value=True, key="only_empty_cb")

    search_btn = st.button("🔄 検索・抽出", type="primary", use_container_width=True, key="search_arrival_btn")

if "arrival_raw_records" not in st.session_state:
    init_s = default_s if use_date_range else None
    init_e = default_e if use_date_range else None
    init_field = _resolve_date_field(use_date_range, date_field_choice)

    with st.spinner("@pocket から入荷対象レコードを取得中..."):
        recs = fetch_arrival_records(
            start_date=init_s,
            end_date=init_e,
            customer_filter=customer_input,
            date_field=init_field,
        )
        st.session_state["arrival_raw_records"] = recs
        df_init = build_arrival_rows(recs, only_empty_arrival=only_empty_cb)
        st.session_state["arrival_df_baseline"] = df_init.copy()
        st.session_state["arrival_df_current"] = df_init.copy()

if search_btn:
    if use_date_range and start_d > end_d:
        st.error("❌ 開始日は終了日以前の日付を指定してください。")
    else:
        d_field = _resolve_date_field(use_date_range, date_field_choice)
        s_arg, e_arg = (start_d, end_d) if use_date_range else (None, None)

        with st.spinner("@pocket から条件に一致するデータを取得中..."):
            recs = fetch_arrival_records(
                start_date=s_arg,
                end_date=e_arg,
                customer_filter=customer_input,
                date_field=d_field,
            )
            st.session_state["arrival_raw_records"] = recs
            df_new = build_arrival_rows(recs, only_empty_arrival=only_empty_cb)
            st.session_state["arrival_df_baseline"] = df_new.copy()
            st.session_state["arrival_df_current"] = df_new.copy()
            st.rerun()

# ==========================================
# 8. メイン画面（入荷リスト編集テーブル ＆ API保存）
# ==========================================
st.markdown("### 📥 入荷リスト（台割明細・日付＆入荷数 書込み）")
st.caption("※デフォルトは「納期（field-46）：当日〜31日後・納期順」です。「入荷予定日」「搬入日」「入荷数」のみ編集でき、変更行のみを自動判定してAPI保存します。")

curr_df = st.session_state.get("arrival_df_current", pd.DataFrame())

if len(curr_df) > 0:
    c_top1, c_top2, c_top3 = st.columns([2.2, 2.0, 3.8])
    with c_top1:
        save_clicked = st.button("💾 変更行をAPI保存", type="primary", use_container_width=True, key="save_arrival_top")
    with c_top2:
        st.metric("表示明細行数", f"{len(curr_df):,} 行")
    with c_top3:
        st.write("")

    display_cols = [
        "_row_key",
        "_recordId",
        "_sub_idx",
        "_sub_id",
        "_noki_sort",
        "明細",
        "納期",
        "受注番号",
        "得意先名",
        "書名",
        "NO",
        "種目",
        "頁数",
        "台数",
        "入荷予定日",
        "搬入日",
        "入荷数",
        "外注先",
    ]
    editor_input_df = curr_df[display_cols].copy()

    col_config = {
        "_row_key": None,
        "_recordId": None,
        "_sub_idx": None,
        "_sub_id": None,
        "_noki_sort": None,
        "明細": st.column_config.LinkColumn(
            "明細",
            help="@ポケットのレコード詳細を開きます",
            display_text="明細へ 🔗",
            width=85,
        ),
        "納期": st.column_config.TextColumn("納期", disabled=True, width=75),
        "受注番号": st.column_config.TextColumn("受注番号", disabled=True, width=95),
        "得意先名": st.column_config.TextColumn("得意先名", disabled=True, width=150),
        "書名": st.column_config.TextColumn("書名", disabled=True, width=220),
        "NO": st.column_config.TextColumn("NO", disabled=True, width=55),
        "種目": st.column_config.TextColumn("種目", disabled=True, width=110),
        "頁数": st.column_config.TextColumn("頁数", disabled=True, width=65),
        "台数": st.column_config.TextColumn("台数", disabled=True, width=65),
        "入荷予定日": st.column_config.TextColumn(
            "入荷予定日【書込み】",
            help="field-42_12（例: 1126, 125, 11/26）",
            width=130,
        ),
        "搬入日": st.column_config.TextColumn(
            "搬入日【書込み】",
            help="field-42_7（例: 1126, 125, 11/26）",
            width=130,
        ),
        "入荷数": st.column_config.TextColumn(
            "入荷数【書込み】",
            help="field-42_14（例: 5000）",
            width=120,
        ),
        "外注先": st.column_config.TextColumn("外注先", disabled=True, width=140),
    }

    edited_df = st.data_editor(
        editor_input_df,
        num_rows="fixed",
        height=720,
        hide_index=True,
        use_container_width=True,
        column_config=col_config,
        key="arrival_data_editor",
    )

    st.session_state["arrival_df_current"] = edited_df.copy()

    if save_clicked:
        apply_arrival_diff_save(
            edited_df=edited_df,
            raw_records=st.session_state.get("arrival_raw_records", []),
        )
else:
    st.info("ℹ️ 条件に一致する入荷対象明細はありません。サイドバーの検索条件や「搬入日が空の明細のみ表示」を切り替えてお試しください。")