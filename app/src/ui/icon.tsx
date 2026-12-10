import MaterialIcons from "@expo/vector-icons/MaterialIcons";
import React from "react";

import { useTheme } from "./theme";

export type IconName = React.ComponentProps<typeof MaterialIcons>["name"];

/** Material icon in the brand colours. Decorative unless `label` is given. */
export function Icon({ name, size = 20, color, label }: { name: IconName; size?: number; color?: string; label?: string }) {
  const t = useTheme();
  return (
    <MaterialIcons
      name={name}
      size={size}
      color={color ?? t.muted}
      accessible={!!label}
      accessibilityLabel={label}
      importantForAccessibility={label ? "yes" : "no-hide-descendants"}
    />
  );
}
