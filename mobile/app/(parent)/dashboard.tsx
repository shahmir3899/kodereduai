import React from 'react';
import { View, Text, ScrollView, TouchableOpacity, StyleSheet } from 'react-native';
import { useRouter, type Href } from 'expo-router';
import { useAuth } from '../../contexts/AuthContext';
import { useChildOverviews, useChildren, useLeaveRequests } from '../../hooks/useParent';
import { attentionItems, childrenLinked } from '../../services/parentPortal';
import AttentionStrip from '../../components/parent/AttentionStrip';
import { useRecentNotifications } from '../../hooks/useManager';
import { useThreads } from '../../hooks/useMessaging';
import { totalUnread } from '../../services/messaging';
import { useRefreshControl } from '../../hooks/useRefreshControl';
import ChildCard from '../../components/parent/ChildCard';
import Card from '../../components/ui/Card';
import Skeleton from '../../components/ui/Skeleton';
import ErrorState from '../../components/ui/ErrorState';
import EmptyState from '../../components/ui/EmptyState';
import HomeHero, { HomeShell } from '../../components/dashboard/HomeHero';
import type { Tile } from '../../components/dashboard/StatTiles';
import { parentFigures, pctTone } from '../../services/homeHero';
import { formatMoney } from '../../services/feeCollect';
import { Colors, FontSize, Spacing, BorderRadius, GlyphSize } from '../../constants/colors';

export default function ParentDashboard() {
  const { user, isModuleEnabled } = useAuth();
  const router = useRouter();
  const children = useChildren();
  const leave = useLeaveRequests();
  const threads = useThreads();
  const kids = children.data ?? [];
  const overviews = useChildOverviews(kids.map((k) => k.student));
  const notifications = useRecentNotifications(isModuleEnabled('notifications'), 3);
  const refreshControl = useRefreshControl(
    children.refetch, leave.refetch, threads.refetch, notifications.refetch,
    () => Promise.all(overviews.map((o) => o.refetch())),  // the child cards, attention strip and banner figures
  );
  const go = (route: string) => router.push(route as Href);

  const shellName = [user?.first_name, user?.last_name].filter(Boolean).join(' ') || user?.username || '';
  if (children.isLoading) return <HomeShell name={shellName}><Skeleton /></HomeShell>;
  if (children.isError && !children.data) return <HomeShell name={shellName}><ErrorState error={children.error} onRetry={() => children.refetch()} /></HomeShell>;

  const unread = totalUnread(threads.data ?? []);
  const pendingLeave = (leave.data ?? []).filter((l) => l.status === 'PENDING').length;
  const name = [user?.first_name, user?.last_name].filter(Boolean).join(' ') || user?.username;
  // Across all linked children: what is owed and how attendance is going.
  const fig = parentFigures(overviews.map((o) => o.data));
  const heroStats: Tile[] = kids.length === 0 ? [] : [
    { label: kids.length === 1 ? 'Child' : 'Children', value: kids.length, route: '/(parent)/children' },
    { label: 'Fees due', value: fig.feesDue == null ? null : formatMoney(fig.feesDue), tone: fig.feesDue == null ? undefined : fig.feesDue > 0 ? 'bad' : 'good', route: '/(parent)/children' },
    { label: 'Attendance', value: fig.attendance == null ? null : `${fig.attendance}%`, tone: pctTone(fig.attendance), route: '/(parent)/children' },
  ];

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content} refreshControl={refreshControl}>
      <HomeHero name={name ?? ''} subtitle={childrenLinked(kids.length) || undefined} stats={heroStats} onPress={go} />
      <AttentionStrip items={attentionItems(kids.map((k, i) => ({ studentId: k.student, overview: overviews[i]?.data })), { unreadMessages: unread })} />

      {kids.length === 0 ? (
        <EmptyState title="No children linked" message="Ask the school office for an invite code to link your child, or switch school above." />
      ) : (
        <>
          <Text style={styles.section}>{kids.length === 1 ? 'Your child' : 'Your children'}</Text>
          {kids.map((c) => <ChildCard key={c.id} child={c} />)}
        </>
      )}

      <View style={styles.actions}>
        <TouchableOpacity accessibilityRole="button" style={styles.quick} onPress={() => go('/(parent)/messages')}>
          <Text style={styles.quickIcon}>💬</Text>
          <Text style={styles.quickLabel}>{unread > 0 ? `Messages (${unread})` : 'Messages'}</Text>
        </TouchableOpacity>
        <TouchableOpacity accessibilityRole="button" style={styles.quick} onPress={() => go('/(parent)/leave')}>
          <Text style={styles.quickIcon}>🗓️</Text>
          <Text style={styles.quickLabel}>{pendingLeave > 0 ? `Leave (${pendingLeave} pending)` : 'Apply leave'}</Text>
        </TouchableOpacity>
        {kids.length === 1 ? (
          <TouchableOpacity accessibilityRole="button" style={styles.quick} onPress={() => go(`/(parent)/children/${kids[0].student}/fees`)}>
            <Text style={styles.quickIcon}>💰</Text>
            <Text style={styles.quickLabel}>Fees</Text>
          </TouchableOpacity>
        ) : null}
        <TouchableOpacity accessibilityRole="button" style={styles.quick} onPress={() => go('/(parent)/my-profile')}>
          <Text style={styles.quickIcon}>👤</Text>
          <Text style={styles.quickLabel}>My profile</Text>
        </TouchableOpacity>
      </View>

      {isModuleEnabled('notifications') ? (
        <>
          <View style={styles.sectionRow}>
            <Text style={styles.section}>Notifications</Text>
            <TouchableOpacity accessibilityRole="button" onPress={() => go('/(parent)/inbox')}><Text style={styles.link}>See all</Text></TouchableOpacity>
          </View>
          <Card style={styles.list}>
            {(notifications.data ?? []).length === 0 ? (
              <Text style={styles.muted}>{notifications.isLoading ? 'Loading…' : 'No notifications.'}</Text>
            ) : (notifications.data ?? []).map((n) => (
              <View key={n.id} style={styles.note}>
                <Text style={[styles.noteTitle, !n.is_read && styles.bold]} numberOfLines={1}>{n.title}</Text>
                <Text style={styles.noteBody} numberOfLines={2}>{n.message}</Text>
              </View>
            ))}
          </Card>
        </>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: Colors.background },
  content: { padding: Spacing.lg, paddingBottom: Spacing.xxxl },
  section: { fontSize: FontSize.lg, fontWeight: '600', color: Colors.text, marginTop: Spacing.xl, marginBottom: Spacing.md },
  sectionRow: { flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between' },
  link: { fontSize: FontSize.sm, color: Colors.primary, fontWeight: '600', marginBottom: Spacing.md },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: Spacing.md, marginTop: Spacing.sm },
  quick: { flexGrow: 1, flexBasis: '30%', alignItems: 'center', backgroundColor: Colors.surface, borderRadius: BorderRadius.md, paddingVertical: Spacing.md },
  quickIcon: { fontSize: GlyphSize.md },
  quickLabel: { fontSize: FontSize.sm, color: Colors.text, marginTop: 4, textAlign: 'center' },
  list: { padding: Spacing.md },
  muted: { fontSize: FontSize.sm, color: Colors.textSecondary },
  note: { paddingVertical: 6 },
  noteTitle: { fontSize: FontSize.sm, color: Colors.text },
  bold: { fontWeight: '700' },
  noteBody: { fontSize: FontSize.xs, color: Colors.textSecondary },
});
