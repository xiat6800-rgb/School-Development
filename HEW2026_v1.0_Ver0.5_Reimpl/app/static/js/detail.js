/**
 * 商品詳細の入札フォーム。
 *
 * 入力 → 確認 → 確定の三段階をクライアント側で切り替える。
 * 価格の最終確認はサーバー側の expected_price で行う。
 */
(() => {
  "use strict";

  const form = document.getElementById("bid-form");
  if (!form) {
    return;
  }

  const inputStep = form.querySelector('[data-step="input"]');
  const confirmStep = form.querySelector('[data-step="confirm"]');
  const amountInput = form.querySelector("#bid_amount");
  const amountOutput = form.querySelector("[data-confirm-amount]");
  const chargeOutput = form.querySelector("[data-confirm-charge]");
  const live = document.getElementById("bid-live");
  const confirmButton = form.querySelector('[data-action="confirm"]');
  const backButton = form.querySelector('[data-action="back"]');
  const submitButton = form.querySelector('button[type="submit"]');

  const currentPrice = Number(form.dataset.currentPrice || 0);
  const isTop = form.dataset.isTop === "true";
  const minimum = currentPrice + 1;

  const formatPoints = (value) => `${Number(value).toLocaleString("ja-JP")} pt`;

  const showMessage = (message) => {
    if (live) {
      live.textContent = message;
    }
  };

  const validate = () => {
    const amount = Number(amountInput.value);
    if (!Number.isInteger(amount)) {
      showMessage("入札額は整数で入力してください。");
      return null;
    }
    if (amount < minimum) {
      showMessage(`入札額は ${formatPoints(minimum)} 以上で入力してください。`);
      return null;
    }
    return amount;
  };

  confirmButton.addEventListener("click", () => {
    const amount = validate();
    if (amount === null) {
      amountInput.focus();
      return;
    }
    const charge = isTop ? amount - currentPrice : amount;
    if (charge <= 0) {
      showMessage("現在価格より高い金額を入力してください。");
      amountInput.focus();
      return;
    }
    amountOutput.textContent = formatPoints(amount);
    chargeOutput.textContent = formatPoints(charge);
    inputStep.hidden = true;
    confirmStep.hidden = false;
    showMessage("");
    if (submitButton) {
      submitButton.focus();
    }
  });

  backButton.addEventListener("click", () => {
    confirmStep.hidden = true;
    inputStep.hidden = false;
    showMessage("");
    amountInput.focus();
  });

  amountInput.addEventListener("input", () => {
    showMessage("");
  });

  form.addEventListener("submit", () => {
    if (submitButton) {
      submitButton.disabled = true;
    }
  });
})();
