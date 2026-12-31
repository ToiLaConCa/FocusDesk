/** The one place that asks this device what day it is, by its own clock. Every page goes by it, so all of them turn over together. */
function formatLocalDate(d) {
  const month = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${month}-${day}`;
}

function localToday() {
  return formatLocalDate(new Date());
}
