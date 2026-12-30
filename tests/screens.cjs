const port = Number(process.env.UI_PORT);
if (!port)
  throw new Error(
    "Run python tests/ui.py to start the temporary SQLite server",
  );
const { chromium } = require("playwright");
(async () => {
  let b = await chromium.launch({
    executablePath: process.env.CHROME || undefined,
  });
  await Promise.all(
    [320, 390, 768, 1440].map(async (w) => {
      let p = await b.newPage({
        viewport: { width: +w, height: 850 },
        baseURL: "http://127.0.0.1:" + port,
      });
      p.setDefaultTimeout(25000);
      p.on("pageerror", (err) => {
        throw err;
      });
      async function shot(n) {
        await p.waitForTimeout(430);
        let d = await p.evaluate(() => document.documentElement.scrollWidth);
        if (d > w) throw new Error([n, w, d].join(" "));
        await p.screenshot({
          path: process.env.SHOTS + "/" + w + "-" + n + ".jpg",
          quality: 80,
          fullPage: true,
        });
      }
      for (let n of [
        "home",
        "products",
        "coffee",
        "cake",
        "product/1",
        "about",
        "contact",
        "signup",
        "login",
        "account",
        "customer",
        "admin",
      ]) {
        if (n === "account") {
          let post = (s, data) => p.request.post("/api/" + s, { data }),
            a = {
              name: "سارا کریمی",
              email: "test" + w + "@example.com",
              password: "abc123",
              confirm_password: "abc123",
              subject: "زمان تحویل سفارش",
              message: "سلام، چه ساعتی برای دریافت سفارش مراجعه کنم؟",
            };
          if ((await post("signup", a)).ok()) {
            await post("login", a);
            await post("ticket", a);
            await post("add_to_cart", { product_id: 1 });
            await post("contact", a);
          } else await post("login", a);
        }
        await p.goto("/" + n);
        await shot(n.replace("/", ""));
        if (n === "products") {
          await p.click('[data-view="list"]');
          await p.waitForSelector(".menu-list .item");
          await shot("list");
          await p.click('[data-view="grid"]');
        }
        if (n === "admin") {
          await p.fill("#passwordInput", "localtest");
          await p.click("#passwordSubmit");
          await p.waitForSelector(".admin-container:not([inert])");
        }
        for (let t of await p.locator("[data-tab]").all()) {
          if (await t.isVisible()) {
            let id = await t.getAttribute("data-tab");
            await t.click();
            await shot(n.replace("/", "") + id);
            if (id === "products" && n === "admin") {
              await p.click("#addProductBtn");
              await shot("edit");
              await p.click("#cancelProductBtn");
            }
          }
        }
        if (n === "customer") {
          await p.click("#newTicketBtn");
          await shot("new");
        }
      }
      await p.close();
    }),
  );
  await b.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
