/* A retrospective exhibit, never passed to the date-scoped chat. */
(() => {
  "use strict";
  const { el, pct } = window.FinView;
  const button = document.getElementById("profit-reveal");
  const forecast = document.getElementById("profit-forecast");
  const receipt = document.getElementById("profit-receipt");
  const money = n => n.toFixed(2);
  let preview;
  async function read(reveal) {
    const response = await fetch("/api/profit-case" + (reveal ? "?reveal=true" : ""), {cache:"no-store"});
    if (!response.ok) throw Error();
    const data = await response.json();
    if (data.card.symbol !== "000977.SZ" || data.card.day !== "2026-04-07" ||
        (reveal && data.build !== preview.build)) throw Error();
    return data;
  }
  function setup(data) {
    preview = data;
    const r = data.card;
    forecast.textContent = r.day + " 收盘后 · " + r.symbol + "。图谱＋量价预测五日 " + pct(r.graph) +
      "（第 1 / " + r.size + "），纯量价 " + pct(r.price) + "（第 " + r.price_rank + " / " + r.size + "）。";
    receipt.replaceChildren(el("p", "", "两组都看涨。预测从研究日收盘算起，但第二天收盘才买入。两种涨幅会差多少？"));
    button.textContent = "揭晓走势与扣费账单";
    button.setAttribute("aria-expanded", "false");
    button.disabled = false;
  }
  function show({card:r, sessions, rows, names, hits, losses}) {
    const audit = el("details");
    audit.append(el("summary", "", "如何选出这笔？查看全部 " + rows.length + " 笔"),
      el("p", "", "2026-01-05 至 11-04 共 " + sessions + " 个研究日，只看" + names.join("、") +
        "在当日可评分股票中图谱排名第一且预测上涨的记录。按日期取第一笔看对且净赚的例子。科创板按 200 股，其余按 100 股。"));
    const table = el("table");
    const head = table.createTHead().insertRow();
    for (const title of ["日期 / 公司", "图谱", "实际", "扣费后"]) head.append(el("th", "", title));
    const body = table.createTBody();
    for (const row of rows) {
      const line = body.insertRow();
      if (row.day === r.day) line.className = "case-row";
      line.append(el("th", "", row.day.slice(5) + " " + row.name));
      for (const value of [row.graph,row.actual,row.net_pct]) line.insertCell().textContent = pct(value);
    }
    audit.append(table);
    receipt.replaceChildren(
      el("strong", "", "五日实际 " + pct(r.actual) + "，模拟净赚 " + money(r.profit) + " 元（" + pct(r.net_pct) + "）"),
      el("p", "", "从 " + money(r.start) + " 涨到 " + money(r.sell) + " 元。两组都看对了方向，也都低估了涨幅。"),
      el("p", "", r.entry + " 买入 " + money(r.buy) + " 元，" + r.exit + " 卖出 " + money(r.sell) +
        " 元。扣买入费 " + money(r.buy_fee) + " 元和卖出费 " + money(r.sell_fee) + " 元，净收益率按含费投入 " + money(r.paid) + " 元算。"),
      el("p", "", rows.length + " 笔中 " + hits + " 笔看对且净赚，" + losses + " 笔净亏。1 月 12 日那笔方向看错，次日低价买入反而赚了。"),
      audit);
    button.textContent = "收起账单";
    button.setAttribute("aria-expanded", "true");
  }
  button.addEventListener("click", async () => {
    if (button.getAttribute("aria-expanded") === "true") return setup(preview);
    button.disabled = true;
    try {
      show(await read(true));
    } catch {
      receipt.textContent = "未能核对五日结算，请重试。";
    } finally {
      button.disabled = false;
    }
  });
  read(false).then(setup).catch(() => {
    forecast.textContent = "当前日期或归档版本不支持这笔复盘。";
  });
})();
