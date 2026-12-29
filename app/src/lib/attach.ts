// Files for a chat question (ADR 0070): picked here, sent once with the question, never stored.
import * as ImagePicker from "expo-image-picker";
import { Platform } from "react-native";

import { base64 } from "./keys";

export interface Attachment { name: string; base64: string; bytes: number; image: boolean; /** Shown as a small preview. */ uri?: string }
export type AttachProblem = "tooLarge" | "wrongType" | "tooMany" | "unreadable";
export class AttachError extends Error {
  constructor(readonly problem: AttachProblem, readonly file: string) {
    super(problem);
  }
}

export const MAX_FILES = 3;
const MAX_BYTES = 5 * 1024 * 1024;
const MAX_SIDE = 2000;
const PHOTOS = ".jpg,.jpeg,.png,.webp";
const DOCUMENTS = ".pdf,.docx,.txt,.md,.csv";
/** Documents are picked through the browser; the phone app offers photos only for now. */
export const canAttachDocuments = Platform.OS === "web";

/** Splits a stored question into its words and the names of its files. */
export function splitFiles(text: string): { text: string; files: string[] } {
  const lines = text.split("\n");
  let end = lines.length;
  while (end > 1 && lines[end - 1].startsWith("📎 ")) end--;
  return { text: lines.slice(0, end).join("\n"), files: lines.slice(end).map((l) => l.slice(3)) };
}
/** The question as the server keeps it: the names of its files under it. */
export const withFiles = (text: string, files: { name: string }[]) => [text, ...files.map((f) => `📎 ${f.name}`)].join("\n");

function choose(accept: string): Promise<File[]> {
  return new Promise((resolve) => {
    const input = Object.assign(document.createElement("input"), { type: "file", accept, multiple: true });
    input.style.display = "none";
    const done = (files: File[]) => { input.remove(); resolve(files); };
    input.addEventListener("change", () => done(Array.from(input.files ?? [])));
    input.addEventListener("cancel", () => done([]));
    document.body.appendChild(input);
    input.click();
  });
}

/** A photo at most 2000 px on its long side, as JPEG: quick to send, and still easy to read. */
async function shrink(file: File): Promise<Blob> {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  if (scale === 1 && file.size < 1024 * 1024) return file;
  const canvas = Object.assign(document.createElement("canvas"), { width: Math.round(bitmap.width * scale), height: Math.round(bitmap.height * scale) });
  const paint = canvas.getContext("2d")!;
  paint.fillStyle = "#fff"; // see-through PNG areas would turn black in a JPEG
  paint.fillRect(0, 0, canvas.width, canvas.height);
  paint.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("canvas"))), "image/jpeg", 0.86));
}

async function read(file: File, image: boolean): Promise<Attachment> {
  if (!(image ? PHOTOS : DOCUMENTS).split(",").some((ext) => file.name.toLowerCase().endsWith(ext))) throw new AttachError("wrongType", file.name);
  let blob: Blob = file;
  if (image) blob = await shrink(file).catch(() => { throw new AttachError("unreadable", file.name); });
  if (!blob.size) throw new AttachError("unreadable", file.name);
  if (blob.size > MAX_BYTES) throw new AttachError("tooLarge", file.name);
  const data = base64(new Uint8Array(await blob.arrayBuffer()));
  return { name: file.name, base64: data, bytes: blob.size, image, uri: image ? `data:${blob.type || "image/jpeg"};base64,${data}` : undefined };
}

/** Opens the file chooser. An empty list means the person closed it. */
export async function pick(kind: "photo" | "document", already: number): Promise<Attachment[]> {
  if (Platform.OS === "web") {
    const files = await choose(kind === "photo" ? PHOTOS : DOCUMENTS);
    if (files.length + already > MAX_FILES) throw new AttachError("tooMany", files[0].name);
    return Promise.all(files.map((f) => read(f, kind === "photo")));
  }
  const res = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], base64: true, quality: 0.6 });
  const asset = res.canceled ? undefined : res.assets?.[0];
  if (!asset?.base64) return [];
  if (already >= MAX_FILES) throw new AttachError("tooMany", asset.fileName ?? "photo.jpg");
  const bytes = Math.floor(asset.base64.length * 0.75);
  if (bytes > MAX_BYTES) throw new AttachError("tooLarge", asset.fileName ?? "photo.jpg");
  return [{ name: asset.fileName ?? "photo.jpg", base64: asset.base64, bytes, image: true, uri: asset.uri }];
}
