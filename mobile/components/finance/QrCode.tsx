import React from 'react';
import Svg, { Path, Rect } from 'react-native-svg';
import { qrPath } from '../../services/feeVouchers';

// A QR code from the server's rows of '1' (dark) and '0', with the white edge scanners need. Always
// black on white, also in dark mode.
export default function QrCode({ rows, size, label = 'QR code' }: { rows: string[]; size: number; label?: string }) {
  const n = rows.length + 4;
  return (
    <Svg width={size} height={size} viewBox={`-2 -2 ${n} ${n}`} accessibilityLabel={label}>
      <Rect x={-2} y={-2} width={n} height={n} fill="#fff" />
      <Path d={qrPath(rows)} fill="#000" />
    </Svg>
  );
}
