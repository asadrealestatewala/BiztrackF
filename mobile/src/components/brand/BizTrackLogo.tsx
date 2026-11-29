import { useState } from 'react';
import { Image, Text, View, type ImageStyle, type StyleProp, type ViewStyle } from 'react-native';

// Bundled copy, used offline or if the server logo can't load.
const bundledLogo = require('../../../assets/biztrack-logo.png');

// The live logo comes from the website (frontend/public/biztrack-logo.png),
// so replacing that file updates the logo in every installed app with no
// reinstall. The server sends it with max-age=0, so phones re-check it.
const WEB_APP_URL = (process.env.EXPO_PUBLIC_WEB_APP_URL || '').replace(/\/+$/, '');
const remoteLogoUri = WEB_APP_URL ? `${WEB_APP_URL}/biztrack-logo.png` : '';

const LOGO_ASPECT = 671 / 503;

const HEIGHTS = {
  sm: 28,
  md: 36,
  lg: 48,
  hero: 80,
} as const;

type BizTrackLogoSize = keyof typeof HEIGHTS;

type BizTrackLogoProps = {
  size?: BizTrackLogoSize;
  showText?: boolean;
  style?: StyleProp<ViewStyle>;
  imageStyle?: StyleProp<ImageStyle>;
  /** Workspace's own logo; when set it replaces the BizTrack logo. */
  workspaceLogoUri?: string | null;
};

export function BizTrackLogo({
  size = 'md',
  showText = false,
  style,
  imageStyle,
  workspaceLogoUri,
}: BizTrackLogoProps) {
  const height = HEIGHTS[size];
  const width = Math.round(height * LOGO_ASPECT);
  const [remoteLoaded, setRemoteLoaded] = useState(false);
  const [remoteFailed, setRemoteFailed] = useState(false);
  const useRemote = !!remoteLogoUri && !remoteFailed;
  const [workspaceFailed, setWorkspaceFailed] = useState(false);

  if (workspaceLogoUri && !workspaceFailed) {
    return (
      <View style={[{ flexDirection: 'row', alignItems: 'center' }, style]}>
        <Image
          source={{ uri: workspaceLogoUri }}
          style={[{ width: width * 1.6, height }, imageStyle]}
          resizeMode="contain"
          accessibilityLabel="Workspace logo"
          onError={() => setWorkspaceFailed(true)}
        />
      </View>
    );
  }

  return (
    <View style={[{ flexDirection: 'row', alignItems: 'center', gap: 10 }, style]}>
      <View style={{ width, height }}>
        {!(useRemote && remoteLoaded) ? (
          <Image
            source={bundledLogo}
            style={[{ position: 'absolute', width, height }, imageStyle]}
            resizeMode="contain"
            accessibilityLabel={useRemote ? undefined : 'BizTrack'}
          />
        ) : null}
        {useRemote ? (
          <Image
            source={{ uri: remoteLogoUri }}
            style={[{ position: 'absolute', width, height, opacity: remoteLoaded ? 1 : 0 }, imageStyle]}
            resizeMode="contain"
            accessibilityLabel="BizTrack"
            onLoad={() => setRemoteLoaded(true)}
            onError={() => setRemoteFailed(true)}
          />
        ) : null}
      </View>
      {showText ? (
        <Text className="text-xl font-bold text-slate-900">BizTrack</Text>
      ) : null}
    </View>
  );
}
