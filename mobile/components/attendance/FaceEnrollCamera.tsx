import React, { useEffect, useRef, useState } from 'react';
import { Modal, View, Text, StyleSheet, TouchableOpacity, ScrollView } from 'react-native';
import { CameraView, useCameraPermissions } from 'expo-camera';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import AsyncStorage from '@react-native-async-storage/async-storage';
import Button from '../ui/Button';
import { useToast } from '../ui/Toast';
import { ENROLL_CAMERA_KEY, PORTRAIT_TIPS, otherFacing, savedFacing, switchLabel, type CameraFacing } from '../../services/faceEnroll';
import { Colors, FontSize, Spacing, BorderRadius } from '../../constants/colors';

interface Props {
  visible: boolean;
  studentName?: string;
  onCapture: (uri: string) => void;
  onClose: () => void;
}

/**
 * Full-screen camera for one enrolment portrait. Built into the app because the
 * phone's own camera app (expo-image-picker) may ignore the back/front request
 * on some Android phones. The front preview is shown as a mirror by the camera
 * itself; the saved photo is the true image either way.
 */
export default function FaceEnrollCamera({ visible, studentName, onCapture, onClose }: Props) {
  const toast = useToast();
  const insets = useSafeAreaInsets();
  const [permission, requestPermission] = useCameraPermissions();
  const [facing, setFacing] = useState<CameraFacing>('back');
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [showRules, setShowRules] = useState(false);
  const cameraRef = useRef<CameraView>(null);

  useEffect(() => {
    if (!visible) return;
    setReady(false);
    AsyncStorage.getItem(ENROLL_CAMERA_KEY).then((v) => setFacing(savedFacing(v))).catch(() => {});
  }, [visible]);

  const flip = () => {
    const next = otherFacing(facing);
    setReady(false);
    setFacing(next);
    AsyncStorage.setItem(ENROLL_CAMERA_KEY, next).catch(() => {});
  };

  const shoot = async () => {
    if (!cameraRef.current || busy) return;
    setBusy(true);
    try {
      const pic = await cameraRef.current.takePictureAsync({ quality: 0.8 });
      if (pic?.uri) onCapture(pic.uri);
    } catch {
      toast.error('Could not take the photo. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  const body = () => {
    if (!permission) return <View style={styles.center}><Text style={styles.light}>Opening the camera...</Text></View>;
    if (!permission.granted) {
      return (
        <View style={styles.center}>
          <Text style={styles.permTitle}>Camera access needed</Text>
          <Text style={styles.permText}>Allow the camera to take the student&apos;s photo. If it was refused before, allow it in your phone settings.</Text>
          <Button title="Allow camera" onPress={requestPermission} />
        </View>
      );
    }
    return (
      <>
        <CameraView ref={cameraRef} style={StyleSheet.absoluteFill} facing={facing} onCameraReady={() => setReady(true)} />
        {/* Face guide: head and shoulders, face inside the oval. */}
        <View pointerEvents="none" style={styles.guideWrap}>
          <View style={styles.oval} />
          <Text style={styles.guideText}>Face inside the oval, head and shoulders</Text>
        </View>
      </>
    );
  };

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onClose} statusBarTranslucent>
      <View style={styles.container}>
        {body()}

        <View style={[styles.topBar, { paddingTop: insets.top + Spacing.sm }]}>
          <TouchableOpacity accessibilityRole="button" accessibilityLabel="Close camera" onPress={onClose} style={styles.topBtn}>
            <Text style={styles.topBtnText}>✕</Text>
          </TouchableOpacity>
          <Text style={styles.title} numberOfLines={1}>{studentName ? `Photo of ${studentName}` : 'Student photo'}</Text>
          <TouchableOpacity accessibilityRole="button" accessibilityLabel="Photos we need" onPress={() => setShowRules((s) => !s)} style={styles.topBtn}>
            <Text style={styles.topBtnText}>?</Text>
          </TouchableOpacity>
        </View>

        {showRules ? (
          <ScrollView style={[styles.rules, { top: insets.top + 64 }]} contentContainerStyle={{ padding: Spacing.md }}>
            <Text style={styles.rulesTitle}>Photos we need</Text>
            {PORTRAIT_TIPS.map((t) => <Text key={t} style={styles.rulesText}>•  {t}</Text>)}
          </ScrollView>
        ) : null}

        {permission?.granted ? (
          <View style={[styles.controls, { paddingBottom: insets.bottom + Spacing.lg }]}>
            <TouchableOpacity accessibilityRole="button" onPress={flip} style={styles.sideBtn} testID="switch-camera">
              <Text style={styles.sideBtnText}>⟲</Text>
              <Text style={styles.sideBtnLabel}>{switchLabel(facing)}</Text>
            </TouchableOpacity>
            <TouchableOpacity accessibilityRole="button" accessibilityLabel="Take photo" onPress={shoot}
              disabled={!ready || busy} style={[styles.shutter, (!ready || busy) && styles.shutterOff]}>
              <View style={styles.shutterInner} />
            </TouchableOpacity>
            <View style={styles.sideBtn}>
              <Text style={styles.sideBtnLabel}>{facing === 'back' ? 'Back camera' : 'Front camera'}</Text>
            </View>
          </View>
        ) : null}
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#000' },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: Spacing.xxl },
  light: { color: Colors.textInverse, fontSize: FontSize.sm },
  permTitle: { color: Colors.textInverse, fontSize: FontSize.lg, fontWeight: '700', marginBottom: Spacing.sm },
  permText: { color: Colors.textInverse, fontSize: FontSize.sm, textAlign: 'center', marginBottom: Spacing.lg },
  guideWrap: { ...StyleSheet.absoluteFillObject, alignItems: 'center', justifyContent: 'center' },
  oval: { width: '62%', aspectRatio: 0.78, borderRadius: 999, borderWidth: 3, borderColor: 'rgba(255,255,255,0.85)', borderStyle: 'dashed' },
  guideText: { marginTop: Spacing.md, color: Colors.textInverse, fontSize: FontSize.sm, backgroundColor: 'rgba(0,0,0,0.5)', paddingHorizontal: Spacing.md, paddingVertical: Spacing.xs, borderRadius: BorderRadius.full },
  topBar: { position: 'absolute', top: 0, left: 0, right: 0, flexDirection: 'row', alignItems: 'center', paddingHorizontal: Spacing.md, paddingBottom: Spacing.sm, backgroundColor: 'rgba(0,0,0,0.45)' },
  topBtn: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  topBtnText: { color: Colors.textInverse, fontSize: FontSize.lg, fontWeight: '700' },
  title: { flex: 1, textAlign: 'center', color: Colors.textInverse, fontSize: FontSize.md, fontWeight: '600' },
  rules: { position: 'absolute', left: Spacing.md, right: Spacing.md, maxHeight: '55%', backgroundColor: 'rgba(0,0,0,0.8)', borderRadius: BorderRadius.lg },
  rulesTitle: { color: Colors.textInverse, fontSize: FontSize.md, fontWeight: '700', marginBottom: Spacing.xs },
  rulesText: { color: Colors.textInverse, fontSize: FontSize.sm, marginTop: Spacing.xs },
  controls: { position: 'absolute', left: 0, right: 0, bottom: 0, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-around', paddingTop: Spacing.lg, backgroundColor: 'rgba(0,0,0,0.45)' },
  sideBtn: { width: 96, minHeight: 52, alignItems: 'center', justifyContent: 'center' },
  sideBtnText: { color: Colors.textInverse, fontSize: 26 },
  sideBtnLabel: { color: Colors.textInverse, fontSize: FontSize.xs, textAlign: 'center' },
  shutter: { width: 74, height: 74, borderRadius: 37, borderWidth: 4, borderColor: Colors.textInverse, alignItems: 'center', justifyContent: 'center' },
  shutterOff: { opacity: 0.4 },
  shutterInner: { width: 58, height: 58, borderRadius: 29, backgroundColor: Colors.textInverse },
});
