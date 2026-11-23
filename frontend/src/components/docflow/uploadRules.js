export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;

export const getUploadFileIssue = (file) => {
  if (!file || typeof file.name !== "string") {
    return "The selected file could not be identified.";
  }
  if (!/\.(pdf|zip)$/i.test(file.name)) {
    return "Only PDF files and ZIP archives are supported.";
  }
  if (!Number.isFinite(file.size) || file.size < 0) {
    return "The selected file size could not be verified.";
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return "Files must be 25 MB or smaller.";
  }
  return null;
};
