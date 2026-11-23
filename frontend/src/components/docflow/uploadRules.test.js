import { getUploadFileIssue, MAX_UPLOAD_BYTES } from "./uploadRules";

const file = (name, size = 1024) => ({ name, size });

describe("upload file rules", () => {
  test("accepts PDF files", () => {
    expect(getUploadFileIssue(file("invoice.pdf"))).toBeNull();
    expect(getUploadFileIssue(file("INVOICE.PDF"))).toBeNull();
  });

  test("accepts ZIP archives", () => {
    expect(getUploadFileIssue(file("invoices.zip"))).toBeNull();
    expect(getUploadFileIssue(file("BATCH.ZIP"))).toBeNull();
  });

  test("rejects unsupported formats", () => {
    expect(getUploadFileIssue(file("receipt.jpg"))).toMatch(/Only PDF files/);
    expect(getUploadFileIssue(file("table.xlsx"))).toMatch(/Only PDF files/);
    expect(getUploadFileIssue(file("document.docx"))).toMatch(/Only PDF files/);
  });

  test("allows files at the 25 MB limit and rejects larger files", () => {
    expect(getUploadFileIssue(file("invoice.pdf", MAX_UPLOAD_BYTES))).toBeNull();
    expect(getUploadFileIssue(file("invoice.pdf", MAX_UPLOAD_BYTES + 1))).toMatch(/25 MB or smaller/);
  });

  test("rejects files with invalid size metadata", () => {
    expect(getUploadFileIssue({ name: "invoice.pdf", size: Number.NaN })).toMatch(/could not be verified/);
  });
});
