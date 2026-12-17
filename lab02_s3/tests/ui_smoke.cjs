// Real browser workflow; screenshot files are actual browser captures.
if (!process.argv.includes("--allow-cloud")) throw new Error("Explicit --allow-cloud required");
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");
const base = "http://127.0.0.1:8092";
const bucket = "lab02-ui-" + randomUUID().slice(0, 8);
const evidence = path.join(__dirname, "..", "evidence", "runs", "cloud-" + bucket);
const key = "notes/hello-s3.txt";
const imageKey = "photos/s3-demo.png";
const text = "Лабораторная работа № 2 — S3\nОбъект загружен через веб-интерфейс.\nПолучить байты можно по имени бакета и ключу.\n";
// Upload the demo image through the same form as a user.
const image = path.join(__dirname, "s3-demo.png");
(async () => {
  fs.mkdirSync(evidence, {recursive:true});
  const browser = await chromium.launch({headless:true, ...(process.env.CHROMIUM_EXECUTABLE_PATH ? {executablePath:process.env.CHROMIUM_EXECUTABLE_PATH} : {})});
  const page = await browser.newPage({viewport:{width:1280,height:850},deviceScaleFactor:1.5,acceptDownloads:true});
  const errors = [];
  let created = false;
  page.on("pageerror", error => errors.push(error.message));
  page.on("dialog", dialog => dialog.accept());
  try {
    await page.goto(base);
    const config = await (await page.request.get(base + "/api/config")).json();
    assert.equal(config.mode, "cloud");
    await page.locator("#status.ok").waitFor();
    await page.locator("#bucket-name").fill(bucket);
    await page.getByRole("button", {name:"Создать",exact:true}).click();
    await page.getByText("Бакет " + bucket + " создан.",{exact:true}).waitFor();
    created = true;
    await page.getByRole("heading",{name:bucket,exact:true}).waitFor();
    await page.screenshot({path:path.join(evidence,"01-bucket-created.png"),fullPage:true});
    console.log("PASS UI create and select bucket",bucket);
    await page.locator("#object-file").setInputFiles({name:"hello-s3.txt",mimeType:"text/plain",buffer:Buffer.from(text)});
    await page.locator("#object-key").fill(key);
    await page.getByRole("button",{name:"Загрузить",exact:true}).click();
    await page.getByRole("cell",{name:key,exact:true}).waitFor();
    await page.locator("#object-file").setInputFiles(image);
    await page.locator("#object-key").fill(imageKey);
    await page.getByRole("button",{name:"Загрузить",exact:true}).click();
    const imgRow = page.getByRole("row").filter({hasText:imageKey});
    const txtRow = page.getByRole("row").filter({hasText:key});
    await imgRow.waitFor();
    await txtRow.waitFor();
    await page.screenshot({path:path.join(evidence,"02-objects.png"),fullPage:true});
    console.log("PASS UI upload and list text + image");
    async function openPreview(row) {
      const newPage = page.context().waitForEvent("page");
      await row.getByRole("link",{name:"Просмотр",exact:true}).click();
      return newPage;
    }
    const textPreview = await openPreview(txtRow);
    await textPreview.locator("pre").filter({hasText:"Лабораторная работа № 2"}).waitFor();
    assert.equal(await textPreview.locator("pre").textContent(), text);
    await textPreview.screenshot({path:path.join(evidence,"03-text-preview.png"),fullPage:true});
    await textPreview.close();
    console.log("PASS UI text preview exact content");
    const imagePreview = await openPreview(imgRow);
    await imagePreview.waitForFunction(() => document.querySelector("img")?.naturalWidth > 0);
    await imagePreview.screenshot({path:path.join(evidence,"04-image-preview.png"),fullPage:true});
    await imagePreview.close();
    console.log("PASS UI image preview");
    const downloadEvent = page.waitForEvent("download");
    await imgRow.getByRole("link",{name:"Скачать",exact:true}).click();
    const download = await downloadEvent;
    assert.equal(download.suggestedFilename(),"s3-demo.png");
    assert.deepEqual(fs.readFileSync(await download.path()),fs.readFileSync(image));
    console.log("PASS UI download exact bytes");
    await page.getByRole("button",{name:"Удалить бакет",exact:true}).click();
    await page.locator("#notice.error").filter({hasText:"HTTP 409"}).waitFor();
    await page.screenshot({path:path.join(evidence,"05-nonempty-bucket.png"),fullPage:true});
    console.log("PASS UI refuses nonempty bucket deletion");
    await txtRow.getByRole("button",{name:"Удалить",exact:true}).click();
    await txtRow.waitFor({state:"detached"});
    await imgRow.getByRole("button",{name:"Удалить",exact:true}).click();
    await imgRow.waitFor({state:"detached"});
    await page.locator("#object-empty").waitFor();
    console.log("PASS UI delete both objects");
    await page.getByRole("button",{name:"Удалить бакет",exact:true}).click();
    await page.getByText("Бакет " + bucket + " удалён.",{exact:true}).waitFor();
    await page.getByRole("button",{name:new RegExp(bucket)}).waitFor({state:"detached"});
    created = false;
    await page.screenshot({path:path.join(evidence,"06-bucket-deleted.png"),fullPage:true});
    assert.deepEqual(errors, []);
    console.log("PASS UI delete bucket; no JS errors");
    console.log("RESULT: 8 browser checks passed");
    console.log("Screenshots:", evidence);
  } finally {
    if (created) {
      for (const cleanupKey of [key,imageKey]) await page.request.delete(base + "/api/buckets/" + bucket + "/object?key=" + encodeURIComponent(cleanupKey));
      await page.request.delete(base + "/api/buckets/" + bucket);
    }
    await browser.close();
  }
})().catch(e => { console.error(e); process.exitCode=1; });
