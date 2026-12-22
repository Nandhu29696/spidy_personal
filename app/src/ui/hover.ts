import { Platform } from "react-native";

/**
 * Shows `label` as the browser's hover message on an icon-only button.
 * react-native-web drops a `title` prop, so on the web it is set on the
 * element itself through a ref. Native apps have no hover, so it does nothing there.
 * Use: <Pressable ref={hoverTitle(label)} ...>
 */
export function hoverTitle(label: string | undefined) {
  return (node: unknown) => {
    if (Platform.OS !== "web" || !node || !label) return;
    const el = node as { setAttribute?: (name: string, value: string) => void };
    el.setAttribute?.("title", label);
  };
}
