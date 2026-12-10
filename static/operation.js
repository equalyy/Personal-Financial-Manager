const kind = document.getElementById("kind");
const categoryField = document.querySelector("[data-operation-field=category]");
const recipientField = document.querySelector("[data-operation-field=recipient]");
const category = document.getElementById("category_id");
const recipient = document.getElementById("recipient_id");

function syncFields() {
  const transfer = kind.value === "transfer";
  categoryField.hidden = transfer;
  category.disabled = transfer;
  category.required = !transfer;
  recipientField.hidden = !transfer;
  recipient.disabled = !transfer;
  recipient.required = transfer;
  for (const option of category.options) {
    option.hidden = Boolean(option.dataset.kind && option.dataset.kind !== kind.value);
    option.disabled = option.hidden;
    if (option.hidden && option.selected) category.value = "";
  }
}

kind.addEventListener("change", syncFields);
syncFields();
