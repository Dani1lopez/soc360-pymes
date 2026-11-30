import { onTestFinished, vi } from "vitest";

export interface DownloadCapture {
  blobs: Blob[];
  filenames: string[];
  revoked: string[];
}

/**
 * Captures what `downloadBlobFile` hands to the browser (blob, file name and
 * revoked URL) and restores the `URL` statics when the test finishes.
 */
export function captureDownloads(objectUrl = "blob:download"): DownloadCapture {
  const capture: DownloadCapture = { blobs: [], filenames: [], revoked: [] };
  const originalCreate = URL.createObjectURL;
  const originalRevoke = URL.revokeObjectURL;
  Object.defineProperty(URL, "createObjectURL", {
    configurable: true,
    writable: true,
    value: (blob: Blob) => {
      capture.blobs.push(blob);
      return objectUrl;
    },
  });
  Object.defineProperty(URL, "revokeObjectURL", {
    configurable: true,
    writable: true,
    value: (url: string) => {
      capture.revoked.push(url);
    },
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    capture.filenames.push(this.download);
  });
  onTestFinished(() => {
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      writable: true,
      value: originalCreate,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      writable: true,
      value: originalRevoke,
    });
  });
  return capture;
}
