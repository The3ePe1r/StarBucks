const port = Number(process.env.UI_PORT);
if (!port)
  throw new Error(
    "Run python tests/ui.py to start the temporary SQLite server",
  );
const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
(async () => {
  let b = await chromium.launch({
    executablePath: process.env.CHROME || undefined,
  });
  await Promise.all(
    [320, 390, 768, 1440].map(async (width) => {
      const p = await b.newPage({
        viewport: { width, height: 820 },
        baseURL: "http://127.0.0.1:" + port,
      });
      p.setDefaultTimeout(35000);
      p.on("pageerror", (err) => {
        throw err;
      });
      const email = Date.now() + width + "@example.com",
        pass = "localtest",
        click = (s) => p.locator(s).first().click(),
        fill = (s, v) => p.locator(s).first().fill(v),
        tab = (t) => click('[data-tab="' + t + '"]');
      async function submit(s, path) {
        const [res] = await Promise.all([
          p.waitForResponse(
            (r) =>
              r.url().includes("/api/" + path) &&
              r.request().method() !== "GET",
          ),
          click(s),
        ]);
        assert(res.ok(), path);
        if (path !== "login")
          assert.equal((await res.json()).success, true, path);
        console.log(width, path);
      }
      await p.goto("/signup");
      for (const [id, v] of Object.entries({
        Name: "آوا",
        Email: email,
        Password: pass,
        ConfirmPassword: pass,
      }))
        await fill("#signup" + id, v);
      await submit("#signupForm button", "signup");
      await p.waitForURL("**/login");
      await fill("#loginEmail", email);
      await fill("#loginPassword", pass);
      await submit("#loginForm button", "login");
      await p.waitForURL("**/home");
      await click(".pager button");
      if (width < 931) {
        await click(".toggle");
        await p.waitForSelector(".sb-nav");
        await click(".toggle");
      }
      await click("#chatToggleBtn");
      await click(".sb-chat-head button");
      await fill("#searchInput", "ماچا");
      await click(".search-result-item");
      await p.waitForURL("**/product/1");
      await submit("#buyButton", "add_to_cart");
      await p.goto("/product/1");
      await tab("reviews");
      await fill("#reviewText", "آزمون محلی");
      await submit("#addReviewForm button", "add_review");
      await p.goto("/account");
      await tab("order-history");
      await p.waitForSelector("#orderHistoryBody tr");
      await click("#clearCartButton");
      await click("#confirmNo");
      await tab("change-password");
      await fill("#currentPassword", pass);
      await fill("#newPassword", pass + "2");
      await fill("#confirmNewPassword", pass + "2");
      await submit("#changePasswordForm button", "change_password");
      await p.goto("/contact");
      await fill("#name", "آوا");
      await fill("#email", email);
      await fill("#message", "پیام آزمایشی");
      await submit("#contactForm button", "contact");
      await p.goto("/customer");
      await click("#newTicketBtn");
      await fill("#ticketSubject", "سفارش");
      await fill("#ticketMessage", "پیگیری سفارش");
      await submit("#newTicketForm [type=submit]", "ticket");
      await fill(".reply-textarea", "زمان دریافت سفارش؟");
      await submit(".send-reply-btn", "ticket/reply");
      await p.goto("/admin");
      await fill("#passwordInput", pass);
      await submit("#passwordSubmit", "admin/login");
      await fill(".admin-reply-textarea", "سفارش آماده است");
      await submit(".admin-reply-btn", "admin/reply");
      await tab("products");
      await click("#addProductBtn");
      await fill("#prodName", "آزمون " + width);
      await fill("#prodPrice", "120000");
      await submit("#productForm [type=submit]", "admin/products");
      await click(".btn-edit");
      await submit("#productForm [type=submit]", "admin/products");
      await tab("orders");
      await p.waitForSelector("#ordersTab .status-select");
      await Promise.all([
        p.waitForResponse((r) => r.url().endsWith("/status") && r.ok()),
        p
          .locator("#ordersTab .status-select")
          .first()
          .selectOption({ index: 1 }),
      ]);
      await p.close();
      console.log(width, "ok");
    }),
  );
  await b.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
