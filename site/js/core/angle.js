// 角度工具（image-space，單位：度）。純數學，任何模組都可以用。

export const round1 = v => Math.round(v * 10) / 10 + 0; // + 0 把 -0 變 0

// yaw 正規化到 (-180, 180]，四捨五入到 0.1°
export function normYaw(v) {
  let r = ((v % 360) + 360) % 360;
  if (r > 180) r -= 360;
  return round1(r <= -180 ? 180 : r);
}

// pitch 限制在 [-90, 90]，四捨五入到 0.1°
export const clampPitch = v => round1(Math.max(-90, Math.min(90, v)));
