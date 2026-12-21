/** Stockage des abonnements et de l'historique d'alertes (MongoDB, ou mémoire pour les tests). */
import { MongoClient, type Collection } from "mongodb";
import type { Alert, Subscription } from "./types.js";

export interface Store {
  getSubscription(userId: string): Promise<Subscription | null>;
  saveSubscription(sub: Subscription): Promise<void>;
  subscriptionsForLine(lineRef: string | undefined, stopId: string | undefined): Promise<Subscription[]>;
  saveAlerts(alerts: Alert[]): Promise<Alert[]>; // renvoie celles réellement nouvelles (dédoublonnées)
  alertsFor(userId: string, limit: number): Promise<Alert[]>;
  upsertUser(userId: string, name: string, provider: string): Promise<void>;
}

export class MemoryStore implements Store {
  subs = new Map<string, Subscription>();
  alerts: Alert[] = [];
  users = new Map<string, { name: string; provider: string }>();

  async getSubscription(userId: string) { return this.subs.get(userId) ?? null; }
  async saveSubscription(sub: Subscription) { this.subs.set(sub.userId, sub); }
  async subscriptionsForLine(lineRef?: string, stopId?: string) {
    return [...this.subs.values()].filter((s) => (lineRef && s.lines.includes(lineRef)) || (stopId && s.stops.includes(stopId)));
  }
  async saveAlerts(alerts: Alert[]) {
    const fresh = alerts.filter((a) => !this.alerts.some((b) => b.userId === a.userId && b.sourceId === a.sourceId));
    this.alerts.push(...fresh);
    return fresh;
  }
  async alertsFor(userId: string, limit: number) {
    return this.alerts.filter((a) => a.userId === userId).sort((a, b) => b.createdAt - a.createdAt).slice(0, limit);
  }
  async upsertUser(userId: string, name: string, provider: string) { this.users.set(userId, { name, provider }); }
}

export class MongoStore implements Store {
  private subs!: Collection<Subscription>;
  private alerts!: Collection<Alert & { expiresAt: Date }>;
  private users!: Collection<{ _id: string; name: string; provider: string; lastLogin: Date }>;

  constructor(private uri: string, private dbName: string) {}

  async connect(): Promise<void> {
    const client = await new MongoClient(this.uri).connect();
    const db = client.db(this.dbName);
    this.subs = db.collection("subscriptions");
    this.alerts = db.collection("alerts");
    this.users = db.collection("users");
    await this.subs.createIndex({ userId: 1 }, { unique: true });
    await this.subs.createIndex({ lines: 1 });
    await this.subs.createIndex({ stops: 1 });
    // Une alerte n'est envoyée qu'une fois par utilisateur et par événement ; historique gardé 7 jours.
    await this.alerts.createIndex({ userId: 1, sourceId: 1 }, { unique: true });
    await this.alerts.createIndex({ expiresAt: 1 }, { expireAfterSeconds: 0 });
  }

  async getSubscription(userId: string) {
    return this.subs.findOne({ userId }, { projection: { _id: 0 } });
  }
  async saveSubscription(sub: Subscription) {
    await this.subs.replaceOne({ userId: sub.userId }, sub, { upsert: true });
  }
  async subscriptionsForLine(lineRef?: string, stopId?: string) {
    const or: object[] = [];
    if (lineRef) or.push({ lines: lineRef });
    if (stopId) or.push({ stops: stopId });
    return or.length ? this.subs.find({ $or: or }, { projection: { _id: 0 } }).toArray() : [];
  }
  async saveAlerts(alerts: Alert[]) {
    const fresh: Alert[] = [];
    for (const a of alerts) {
      try {
        await this.alerts.insertOne({ ...a, expiresAt: new Date(a.createdAt + 7 * 86_400_000) });
        fresh.push(a);
      } catch (e: any) {
        if (e?.code !== 11000) throw e; // 11000 = doublon : déjà envoyée
      }
    }
    return fresh;
  }
  async alertsFor(userId: string, limit: number) {
    return this.alerts.find({ userId }, { projection: { _id: 0, expiresAt: 0 } }).sort({ createdAt: -1 }).limit(limit).toArray();
  }
  async upsertUser(userId: string, name: string, provider: string) {
    await this.users.updateOne({ _id: userId }, { $set: { name, provider, lastLogin: new Date() } }, { upsert: true });
  }
}
