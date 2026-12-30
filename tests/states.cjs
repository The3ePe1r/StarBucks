const port = Number(process.env.UI_PORT);
if (!port) throw new Error("Run python tests/ui.py");
const { chromium } = require("playwright");
(async () => {
  let b = await chromium.launch({
    executablePath: process.env.CHROME || undefined,
  });
  await Promise.all(
    [320, 390, 768, 1440].map(async (w) => {
      let p = await b.newPage({
        viewport: { width: w, height: 820 },
        baseURL: "http://127.0.0.1:" + port,
      });
      p.setDefaultTimeout(20000);
      await p.route("**/api/chat", (r) =>
        r.fulfill({
          json: {
            success: true,
            reply: "سفارش‌های خود را در حساب کاربری ببینید.",
          },
        }),
      );
      await p.goto("/home");
      await p.click("#chatToggleBtn");
      await p.fill("#chatInput", "سفارشم را چطور پیگیری کنم؟");
      await p.click("#chatSendBtn");
      await p.waitForSelector('.chat-line:not(.mine):has-text("سفارش‌های")');
      await p.screenshot({ path: process.env.SHOTS + "/" + w + "-chat.jpg" });
      await p.goto("/admin");
      await p.fill("#passwordInput", "localtest");
      await p.click("#passwordSubmit");
      for (const state of ["empty", "error"]) {
        await p.route("**/api/admin/orders", (r) =>
          r.fulfill({ status: state === "empty" ? 200 : 500, json: [] }),
        );
        await p.click("[data-tab=orders]");
        await p.waitForSelector(
          '#ordersContainer .empty-state:has-text("' +
            (state === "empty" ? "هنوز" : "خطا") +
            '")',
        );
        await p.screenshot({
          path: process.env.SHOTS + "/" + w + "-" + state + ".jpg",
        });
      }
      await p.close();
      console.log(w, "ok");
    }),
  );
  await b.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
