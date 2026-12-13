import * as DocumentPicker from "expo-document-picker";
import { File as DeviceFile } from "expo-file-system";
import { Platform } from "react-native";
import { ApiError, newKey } from "./api";

const LIMIT = 10 * 1024 * 1024;

export type Picked = { name: string; bytes: Uint8Array; key: string };
export type SourceFile = { uri: string; size?: number; file?: File; name: string; key: string };

export async function selectFiles(multiple: boolean): Promise<SourceFile[]> {
  const result = await DocumentPicker.getDocumentAsync({
    type: ["application/pdf", "image/jpeg", "image/png", "image/heic", "image/heif"],
    copyToCacheDirectory: true,
    multiple,
  });
  if (result.canceled) return [];
  return result.assets.map(file => ({ ...file, key: newKey() }));
}

export async function readFile(asset: SourceFile): Promise<Picked> {
  if (asset.size != null && asset.size > LIMIT) throw new ApiError(413, "file_too_large");
  const bytes = Platform.OS === "web" && asset.file
    ? new Uint8Array(await asset.file.arrayBuffer())
    : await new DeviceFile(asset.uri).bytes();
  if (!bytes.length) throw new ApiError(415, "unsupported_file_type");
  if (bytes.length > LIMIT) throw new ApiError(413, "file_too_large");
  return { name: asset.name || "file", bytes, key: asset.key };
}

export async function pickFile(): Promise<Picked | null> {
  const [file] = await selectFiles(false);
  return file ? readFile(file) : null;
}
