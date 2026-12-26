#!/usr/bin/env python3
"""Street Legends: native Kotlin Play Billing for Bonus bundles only.

Creates frontend/modules/bonus-billing (local Expo module, autolinked,
survives prebuild) using Google Play Billing Library 8.3.0 directly from
Kotlin, and rewrites frontend/components/BonusBundles.tsx (based on the
GitHub version, v2 product IDs) to use only that native module.
God Potions, backend, grants, prices and UI are untouched.
Idempotent: re-running rewrites identical files and prints the marker.
"""
import os
import sys

MARKER = "BONUS_NATIVE_BILLING_OK"
PACKAGE = "com.emergent.streetempiretest.xfvyzd"
APP_JSON = os.path.join("frontend", "app.json")
BONUS = os.path.join("frontend", "components", "BonusBundles.tsx")

FILES = {}
FILES['frontend/components/BonusBundles.tsx'] = r'''import React, { useEffect, useState, useRef } from 'react';
import {
  View,
  Text,
  Image,
  StyleSheet,
  TouchableOpacity,
  Alert,
  ActivityIndicator,
  Platform,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import api from '../services/api';

// Bonus bundles use the native Kotlin Play Billing module
// (frontend/modules/bonus-billing), NOT the JS billing wrapper. God
// Potions keep using the wrapper in their own component. The native module
// is not present in Expo Go / web, so the require is guarded.
let BonusBilling: any = null;
if (Platform.OS === 'android') {
  try {
    BonusBilling = require('../modules/bonus-billing/src').default;
  } catch (e) {
    console.log('BonusBilling native module not available:', e);
  }
}

// Bonus bundles - real money via Google Play Billing.
// These product IDs must be created in Play Console (same as the God
// Potions) before they can be bought. Prices below are the fallback
// shown until Play returns the live product price.
const SKUS = ['bonus_cash_100k_v2', 'bonus_cash_250k_v2', 'bonus_pack_500k_v2', 'bonus_pack_1m_v2'];

const BUNDLE_META: Record<string, { name: string; contents: string[]; fallbackPrice: string; icon: keyof typeof Ionicons.glyphMap; color: string }> = {
  bonus_cash_100k_v2: {
    name: '$100,000 Cash',
    contents: ['$100,000 in-game cash'],
    fallbackPrice: '$10.00',
    icon: 'cash',
    color: '#2ecc71',
  },
  bonus_cash_250k_v2: {
    name: '$250,000 Cash',
    contents: ['$250,000 in-game cash'],
    fallbackPrice: '$25.00',
    icon: 'cash',
    color: '#27ae60',
  },
  bonus_pack_500k_v2: {
    name: '$500,000 Pack',
    contents: ['$500,000 in-game cash', '5x Health MK1 (full HP restore)', '5x Energy MK1 (full Energy restore)'],
    fallbackPrice: '$50.00',
    icon: 'gift',
    color: '#f39c12',
  },
  bonus_pack_1m_v2: {
    name: '$1,000,000 Pack',
    contents: ['$1,000,000 in-game cash', '5x Health MK1 (full HP restore)', '5x Energy MK1 (full Energy restore)', '1x Infinite Health (1 hour)', '1x Infinite Energy (1 hour)'],
    fallbackPrice: '$100.00',
    icon: 'diamond',
    color: '#9b59b6',
  },
};

export function BonusBundles({ playerId }: { playerId: string | null }) {
  const [connecting, setConnecting] = useState(true);
  const [products, setProducts] = useState<any[]>([]);
  const [diag, setDiag] = useState<string>('');
  const [buying, setBuying] = useState<string | null>(null);
  const [mk1, setMk1] = useState<{ health_mk1: number; energy_mk1: number }>({ health_mk1: 0, energy_mk1: 0 });
  const [using, setUsing] = useState<string | null>(null);
  const playerIdRef = useRef(playerId);
  playerIdRef.current = playerId;

  const refreshMk1 = async () => {
    const pid = playerIdRef.current;
    if (!pid) return;
    try {
      const res = await api.get(`/players/${pid}/bonus-items`);
      const b = res.data || {};
      setMk1({
        health_mk1: b.health_mk1 || 0,
        energy_mk1: b.energy_mk1 || 0,
      });
    } catch (_) {
      // Backend may predate the bonus endpoints; ignore.
    }
  };

  useEffect(() => {
    if (Platform.OS !== 'android') {
      setConnecting(false);
      return;
    }
    let mounted = true;
    (async () => {
      try {
        if (!BonusBilling) {
          if (mounted) setDiag('native module missing from this build');
          return;
        }
        const result = await BonusBilling.queryProducts(SKUS);
        if (mounted) {
          setProducts(result?.products || []);
          const unfetched = (result?.unfetched || [])
            .map((u: any) => `${u.productId}:${u.statusCode}`)
            .join(', ');
          setDiag(
            `native code ${result?.responseCode}` +
              (result?.debugMessage ? ` ${result.debugMessage}` : '') +
              (unfetched ? ` unfetched ${unfetched}` : '')
          );
        }
        await refreshMk1();
      } catch (e: any) {
        console.warn('BonusBundles native billing query failed:', e);
        if (mounted) setDiag(`native query error ${e?.code || ''} ${e?.message || e}`);
      } finally {
        if (mounted) setConnecting(false);
      }
    })();
    return () => {
      mounted = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (Platform.OS !== 'android') return null;

  const buy = async (sku: string) => {
    if (!playerIdRef.current) {
      Alert.alert('Login Required', 'Log in before buying a bundle.');
      return;
    }
    // DIAG-GUARD: do not start a purchase Play has not sent us yet.
    // Buying an unknown SKU can hang and never fire
    // either listener, leaving the BUY button spinning. If Play has not
    // returned this product, tell the user instead of hanging.
    const known = !!BonusBilling && products.some((x: any) => (x.id ?? x.productId) === sku);
    if (!known) {
      Alert.alert(
        'Not Ready Yet',
        'Play Store has not sent this product to your phone yet. Close the app fully and reopen it, or clear the Play Store cache and try again.'
      );
      return;
    }
    try {
      setBuying(sku);
      const purchase = await BonusBilling.buyProduct(sku);
      const pid = playerIdRef.current;
      if (!pid) throw new Error('Not logged in');
      const res = await api.post('/iap/grant-bonus', {
        player_id: pid,
        product_id: purchase.productId,
        purchase_token: purchase.purchaseToken,
      });
      // Backend already consumed the token during verification; a local
      // consume can fail with ITEM_NOT_OWNED, which is fine.
      try {
        await BonusBilling.consumePurchase(purchase.purchaseToken);
      } catch (_) {}
      await refreshMk1();
      const meta = BUNDLE_META[purchase.productId];
      Alert.alert(
        'Bonus Granted!',
        res.data?.message || `${meta?.name || 'Bundle'} is yours.`
      );
    } catch (e: any) {
      if (e?.code === 'E_USER_CANCELLED') return;
      if (e?.code === 'E_PENDING_PURCHASE') {
        Alert.alert('Payment Pending', 'Your payment is still processing. The bundle lands once Google completes it.');
        return;
      }
      Alert.alert('Purchase Failed', e?.response?.data?.detail || e?.message || 'Could not complete the purchase.');
    } finally {
      setBuying(null);
    }
  };

  const useMk1 = async (item: 'health_mk1' | 'energy_mk1') => {
    const pid = playerIdRef.current;
    if (!pid) return;
    try {
      setUsing(item);
      const res = await api.post('/iap/use-mk1', { player_id: pid, item });
      await refreshMk1();
      Alert.alert('Used!', res.data?.message || 'Restored.');
    } catch (err: any) {
      Alert.alert('Could Not Use', err?.response?.data?.detail || err?.message || 'Try again.');
    } finally {
      setUsing(null);
    }
  };

  const priceFor = (sku: string) => {
    const p = products.find((x: any) => (x.id ?? x.productId) === sku);
    return p?.formattedPrice || p?.displayPrice || p?.localizedPrice || BUNDLE_META[sku]?.fallbackPrice || '';
  };

  return (
    <View style={styles.section}>
      <Image source={require('../assets/bonus-banner.jpg')} style={styles.banner} resizeMode="cover" />

      <View style={styles.sectionHeader}>
        <Ionicons name="gift" size={18} color="#f39c12" />
        <Text style={styles.sectionTitle}>BONUS BUNDLES</Text>
        <View style={styles.realMoneyBadge}>
          <Text style={styles.realMoneyText}>REAL MONEY</Text>
        </View>
      </View>
      <Text style={{ color: '#f39c12', fontSize: 12, marginBottom: 8 }}>
        Play sent {products.length}/4 products{products.length > 0 ? `: ${products.map((x: any) => x.id ?? x.productId).join(', ')}` : ' - none yet'}{diag ? ` (${diag})` : ''}
      </Text>

      {(mk1.health_mk1 > 0 || mk1.energy_mk1 > 0) && (
        <View style={styles.mk1Row}>
          <View style={styles.mk1Chip}>
            <Ionicons name="medkit" size={16} color="#e74c3c" />
            <Text style={styles.mk1Text}>Health MK1 x{mk1.health_mk1}</Text>
            <TouchableOpacity
              style={styles.useBtn}
              onPress={() => useMk1('health_mk1')}
              disabled={using === 'health_mk1' || mk1.health_mk1 <= 0}
            >
              <Text style={styles.useText}>{using === 'health_mk1' ? '...' : 'USE'}</Text>
            </TouchableOpacity>
          </View>
          <View style={styles.mk1Chip}>
            <Ionicons name="flash" size={16} color="#3498db" />
            <Text style={styles.mk1Text}>Energy MK1 x{mk1.energy_mk1}</Text>
            <TouchableOpacity
              style={styles.useBtn}
              onPress={() => useMk1('energy_mk1')}
              disabled={using === 'energy_mk1' || mk1.energy_mk1 <= 0}
            >
              <Text style={styles.useText}>{using === 'energy_mk1' ? '...' : 'USE'}</Text>
            </TouchableOpacity>
          </View>
        </View>
      )}

      {connecting ? (
        <View style={styles.loadingRow}>
          <ActivityIndicator size="small" color="#f39c12" />
          <Text style={styles.loadingText}>Connecting to Play Store...</Text>
        </View>
      ) : (
        SKUS.map((sku) => {
          const meta = BUNDLE_META[sku];
          const isBuying = buying === sku;
          return (
            <View key={sku} style={[styles.card, { borderLeftColor: meta.color, borderLeftWidth: 3 }]}>
              <View style={[styles.iconWrap, { backgroundColor: `${meta.color}18` }]}>
                <Ionicons name={meta.icon} size={26} color={meta.color} />
              </View>
              <View style={styles.info}>
                <Text style={styles.name}>{meta.name}</Text>
                {meta.contents.map((c) => (
                  <Text key={c} style={styles.desc}>• {c}</Text>
                ))}
                <Text style={styles.price}>{priceFor(sku)}</Text>
              </View>
              <TouchableOpacity
                style={[styles.buyBtn, { backgroundColor: meta.color }, isBuying && styles.buyBtnDisabled]}
                onPress={() => buy(sku)}
                disabled={isBuying}
              >
                {isBuying ? (
                  <ActivityIndicator size="small" color="#fff" />
                ) : (
                  <Text style={styles.buyText}>BUY</Text>
                )}
              </TouchableOpacity>
            </View>
          );
        })
      )}

      {!connecting && products.length === 0 && (
        <Text style={styles.note}>
          Store products are syncing — if buying fails, the products aren't live in Play Console yet.
        </Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  section: {
    backgroundColor: '#141414',
    borderRadius: 12,
    padding: 12,
    marginHorizontal: 12,
    marginBottom: 12,
    borderWidth: 1,
    borderColor: '#2a2a2a',
  },
  banner: {
    width: '100%',
    height: 170,
    borderRadius: 10,
    marginBottom: 12,
  },
  sectionHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    marginBottom: 10,
  },
  sectionTitle: {
    color: '#fff',
    fontSize: 15,
    fontWeight: '800',
    letterSpacing: 1,
    flex: 1,
  },
  realMoneyBadge: {
    backgroundColor: '#f39c12',
    borderRadius: 6,
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  realMoneyText: {
    color: '#000',
    fontSize: 10,
    fontWeight: '800',
  },
  mk1Row: {
    flexDirection: 'row',
    gap: 8,
    marginBottom: 10,
  },
  mk1Chip: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    backgroundColor: '#1e1e1e',
    borderRadius: 10,
    paddingHorizontal: 10,
    paddingVertical: 8,
  },
  mk1Text: {
    color: '#fff',
    fontSize: 12,
    fontWeight: '700',
    flex: 1,
  },
  useBtn: {
    backgroundColor: '#f39c12',
    borderRadius: 6,
    paddingHorizontal: 10,
    paddingVertical: 5,
  },
  useText: {
    color: '#000',
    fontSize: 11,
    fontWeight: '800',
  },
  loadingRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    paddingVertical: 8,
  },
  loadingText: {
    color: '#888',
    fontSize: 13,
  },
  card: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#1e1e1e',
    borderRadius: 10,
    padding: 10,
    marginBottom: 8,
    gap: 10,
  },
  iconWrap: {
    width: 48,
    height: 48,
    borderRadius: 24,
    alignItems: 'center',
    justifyContent: 'center',
  },
  info: {
    flex: 1,
  },
  name: {
    color: '#fff',
    fontSize: 14,
    fontWeight: '700',
  },
  desc: {
    color: '#999',
    fontSize: 12,
    marginTop: 2,
  },
  price: {
    color: '#f39c12',
    fontSize: 14,
    fontWeight: '800',
    marginTop: 4,
  },
  buyBtn: {
    borderRadius: 10,
    paddingHorizontal: 18,
    paddingVertical: 10,
    minWidth: 78,
    alignItems: 'center',
  },
  buyBtnDisabled: {
    opacity: 0.6,
  },
  buyText: {
    color: '#fff',
    fontSize: 14,
    fontWeight: '800',
  },
  note: {
    color: '#666',
    fontSize: 11,
    marginTop: 4,
    fontStyle: 'italic',
  },
});
'''
FILES['frontend/modules/bonus-billing/android/build.gradle'] = r'''// Native Play Billing for Bonus bundles only. God Potions stay on
// react-native-iap, so this pins the last 8.x Billing Library (8.3.0):
// current, supported until Aug 2027, compileSdk 34+ / minSdk 23, and it
// does not force a PBL 9 upgrade underneath react-native-iap. The APIs
// used here (queryProductDetailsAsync, launchBillingFlow, consumeAsync,
// enableAutoServiceReconnection) are the same in 8.x and 9.x.
apply plugin: 'com.android.library'
apply plugin: 'expo-module-gradle-plugin'

group = 'expo.modules.bonusbilling'
version = '1.0.0'

android {
  namespace "expo.modules.bonusbilling"
  defaultConfig {
    minSdkVersion 24
  }
  lintOptions {
    abortOnError false
  }
}

dependencies {
  implementation 'com.android.billingclient:billing-ktx:8.3.0'
}
'''
FILES['frontend/modules/bonus-billing/android/src/main/AndroidManifest.xml'] = r'''<manifest xmlns:android="http://schemas.android.com/apk/res/android">
  <uses-permission android:name="com.android.vending.BILLING" />
</manifest>
'''
FILES['frontend/modules/bonus-billing/android/src/main/java/expo/modules/bonusbilling/BonusBillingModule.kt'] = r'''package expo.modules.bonusbilling

import android.app.Activity
import com.android.billingclient.api.BillingClient
import com.android.billingclient.api.BillingClientStateListener
import com.android.billingclient.api.BillingFlowParams
import com.android.billingclient.api.BillingResult
import com.android.billingclient.api.ConsumeParams
import com.android.billingclient.api.PendingPurchasesParams
import com.android.billingclient.api.ProductDetails
import com.android.billingclient.api.Purchase
import com.android.billingclient.api.PurchasesUpdatedListener
import com.android.billingclient.api.QueryProductDetailsParams
import expo.modules.kotlin.Promise
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/**
 * Native Google Play Billing Library integration for Street Legends Bonus
 * bundles only. God Potions stay on react-native-iap.
 *
 * JS API:
 *  - queryProducts(skus) -> { responseCode, debugMessage, products:
 *      [{ productId, title, name, description, formattedPrice }],
 *      unfetched: [{ productId, statusCode }] }
 *  - buyProduct(sku) -> { productId, purchaseToken, orderId, purchaseState }
 *      rejects E_USER_CANCELLED on cancel, E_PENDING_PURCHASE when the
 *      purchase is pending (deferred payment), other codes carry the
 *      BillingResult response code in the message.
 *  - consumePurchase(purchaseToken) -> { responseCode, debugMessage }
 */
class BonusBillingModule : Module(), PurchasesUpdatedListener {

  private var billingClient: BillingClient? = null
  private val productCache = mutableMapOf<String, ProductDetails>()
  private var pendingBuyPromise: Promise? = null
  private var pendingBuySku: String? = null

  private fun client(): BillingClient? {
    billingClient?.let { return it }
    val context = appContext.reactContext ?: return null
    val created = BillingClient.newBuilder(context)
      .setListener(this)
      .enablePendingPurchases(
        PendingPurchasesParams.newBuilder()
          .enableOneTimeProducts()
          .build()
      )
      .enableAutoServiceReconnection()
      .build()
    billingClient = created
    return created
  }

  /** Run [block] once the client is connected, or reject [promise]. */
  private fun withConnection(promise: Promise, block: (BillingClient) -> Unit) {
    val client = client()
    if (client == null) {
      promise.reject("E_NO_CONTEXT", "No Android context available for BillingClient", null)
      return
    }
    if (client.isReady) {
      block(client)
      return
    }
    client.startConnection(object : BillingClientStateListener {
      override fun onBillingSetupFinished(result: BillingResult) {
        if (result.responseCode == BillingClient.BillingResponseCode.OK) {
          block(client)
        } else {
          promise.reject(
            "E_BILLING_SETUP",
            "Billing setup failed: code=${result.responseCode} ${result.debugMessage}",
            null
          )
        }
      }

      override fun onBillingServiceDisconnected() {
        // enableAutoServiceReconnection retries in the background; the
        // in-flight call (if any) reports through its own callback.
      }
    })
  }

  private fun queryInternal(
    client: BillingClient,
    skus: List<String>,
    onDone: (BillingResult, List<ProductDetails>, List<Map<String, Any?>>) -> Unit
  ) {
    val productList = skus.map { sku ->
      QueryProductDetailsParams.Product.newBuilder()
        .setProductId(sku)
        .setProductType(BillingClient.ProductType.INAPP)
        .build()
    }
    val params = QueryProductDetailsParams.newBuilder()
      .setProductList(productList)
      .build()
    client.queryProductDetailsAsync(params) { result, queryResult ->
      val details = queryResult.productDetailsList ?: emptyList()
      details.forEach { productCache[it.productId] = it }
      val unfetched = (queryResult.unfetchedProductList ?: emptyList()).map {
        mapOf<String, Any?>(
          "productId" to it.productId,
          "statusCode" to it.statusCode
        )
      }
      onDone(result, details, unfetched)
    }
  }

  override fun onPurchasesUpdated(result: BillingResult, purchases: MutableList<Purchase>?) {
    val promise = pendingBuyPromise ?: return
    val sku = pendingBuySku
    pendingBuyPromise = null
    pendingBuySku = null
    when (result.responseCode) {
      BillingClient.BillingResponseCode.OK -> {
        val purchase = purchases?.firstOrNull { sku == null || it.products.contains(sku) }
          ?: purchases?.firstOrNull()
        if (purchase == null) {
          promise.reject("E_NO_PURCHASE", "Billing returned OK with no purchase", null)
          return
        }
        when (purchase.purchaseState) {
          Purchase.PurchaseState.PURCHASED -> promise.resolve(
            mapOf<String, Any?>(
              "productId" to (purchase.products.firstOrNull() ?: sku),
              "purchaseToken" to purchase.purchaseToken,
              "orderId" to purchase.orderId,
              "purchaseState" to purchase.purchaseState,
              "isAcknowledged" to purchase.isAcknowledged
            )
          )
          Purchase.PurchaseState.PENDING -> promise.reject(
            "E_PENDING_PURCHASE",
            "Purchase is pending payment and has not completed yet",
            null
          )
          else -> promise.reject(
            "E_PURCHASE_STATE",
            "Unexpected purchase state ${purchase.purchaseState}",
            null
          )
        }
      }
      BillingClient.BillingResponseCode.USER_CANCELED ->
        promise.reject("E_USER_CANCELLED", "User cancelled the purchase", null)
      else -> promise.reject(
        "E_BILLING_${result.responseCode}",
        "Purchase failed: code=${result.responseCode} ${result.debugMessage}",
        null
      )
    }
  }

  override fun definition() = ModuleDefinition {
    Name("BonusBilling")

    AsyncFunction("queryProducts") { skus: List<String>, promise: Promise ->
      withConnection(promise) { client ->
        queryInternal(client, skus) { result, details, unfetched ->
          promise.resolve(
            mapOf<String, Any?>(
              "responseCode" to result.responseCode,
              "debugMessage" to result.debugMessage,
              "products" to details.map { pd ->
                mapOf<String, Any?>(
                  "productId" to pd.productId,
                  "title" to pd.title,
                  "name" to pd.name,
                  "description" to pd.description,
                  "formattedPrice" to pd.oneTimePurchaseOfferDetails?.formattedPrice
                )
              },
              "unfetched" to unfetched
            )
          )
        }
      }
    }

    AsyncFunction("buyProduct") { sku: String, promise: Promise ->
      if (pendingBuyPromise != null) {
        promise.reject("E_BUY_IN_PROGRESS", "Another Bonus purchase is already in progress", null)
        return@AsyncFunction
      }
      withConnection(promise) { client ->
        val cached = productCache[sku]
        if (cached != null) {
          launchFlow(client, cached, sku, promise)
        } else {
          // Cache empty (buy tapped before query finished): re-query first.
          queryInternal(client, listOf(sku)) { result, details, _ ->
            val pd = details.firstOrNull { it.productId == sku }
            if (pd == null) {
              promise.reject(
                "E_PRODUCT_NOT_FOUND",
                "Play did not return product $sku: code=${result.responseCode} ${result.debugMessage}",
                null
              )
            } else {
              launchFlow(client, pd, sku, promise)
            }
          }
        }
      }
    }

    AsyncFunction("consumePurchase") { purchaseToken: String, promise: Promise ->
      withConnection(promise) { client ->
        val params = ConsumeParams.newBuilder()
          .setPurchaseToken(purchaseToken)
          .build()
        client.consumeAsync(params) { result, _ ->
          promise.resolve(
            mapOf<String, Any?>(
              "responseCode" to result.responseCode,
              "debugMessage" to result.debugMessage
            )
          )
        }
      }
    }
  }

  private fun launchFlow(client: BillingClient, details: ProductDetails, sku: String, promise: Promise) {
    val activity: Activity? = appContext.currentActivity
    if (activity == null) {
      promise.reject("E_NO_ACTIVITY", "No current activity to launch the billing flow", null)
      return
    }
    val productParams = BillingFlowParams.ProductDetailsParams.newBuilder()
      .setProductDetails(details)
    val offerToken = details.oneTimePurchaseOfferDetails?.offerToken
    if (!offerToken.isNullOrEmpty()) {
      productParams.setOfferToken(offerToken)
    }
    val flowParams = BillingFlowParams.newBuilder()
      .setProductDetailsParamsList(listOf(productParams.build()))
      .build()
    pendingBuyPromise = promise
    pendingBuySku = sku
    val result = client.launchBillingFlow(activity, flowParams)
    if (result.responseCode != BillingClient.BillingResponseCode.OK) {
      pendingBuyPromise = null
      pendingBuySku = null
      if (result.responseCode == BillingClient.BillingResponseCode.USER_CANCELED) {
        promise.reject("E_USER_CANCELLED", "User cancelled the purchase", null)
      } else {
        promise.reject(
          "E_BILLING_${result.responseCode}",
          "Could not launch billing flow: code=${result.responseCode} ${result.debugMessage}",
          null
        )
      }
    }
    // On OK the result arrives through onPurchasesUpdated.
  }
}
'''
FILES['frontend/modules/bonus-billing/expo-module.config.json'] = r'''{
  "platforms": ["android"],
  "android": {
    "modules": ["expo.modules.bonusbilling.BonusBillingModule"]
  }
}
'''
FILES['frontend/modules/bonus-billing/package.json'] = r'''{
  "name": "bonus-billing",
  "version": "1.0.0",
  "description": "Native Google Play Billing Library module for Street Legends Bonus bundles (Android only).",
  "main": "src/index.ts",
  "types": "src/index.ts",
  "private": true
}
'''
FILES['frontend/modules/bonus-billing/src/index.ts'] = r'''import { requireNativeModule } from 'expo-modules-core';

export interface BonusProduct {
  productId: string;
  title: string;
  name: string;
  description: string;
  formattedPrice: string | null;
}

export interface BonusQueryResult {
  responseCode: number;
  debugMessage: string;
  products: BonusProduct[];
  unfetched: { productId: string; statusCode: number }[];
}

export interface BonusPurchase {
  productId: string;
  purchaseToken: string;
  orderId: string | null;
  purchaseState: number;
  isAcknowledged: boolean;
}

export interface BonusConsumeResult {
  responseCode: number;
  debugMessage: string;
}

interface BonusBillingNative {
  queryProducts(skus: string[]): Promise<BonusQueryResult>;
  buyProduct(sku: string): Promise<BonusPurchase>;
  consumePurchase(purchaseToken: string): Promise<BonusConsumeResult>;
}

// Throws where the native module is not in the build (Expo Go / web);
// callers require() this file inside try/catch.
const BonusBilling = requireNativeModule<BonusBillingNative>('BonusBilling');

export default BonusBilling;
'''

CHECKS = [
    ("frontend/modules/bonus-billing/expo-module.config.json", ["expo.modules.bonusbilling.BonusBillingModule"]),
    ("frontend/modules/bonus-billing/android/build.gradle", ["billing-ktx:8.3.0", "expo-module-gradle-plugin"]),
    ("frontend/modules/bonus-billing/android/src/main/AndroidManifest.xml", ["com.android.vending.BILLING"]),
    ("frontend/modules/bonus-billing/android/src/main/java/expo/modules/bonusbilling/BonusBillingModule.kt",
     ["BillingClient.newBuilder", "queryProductDetailsAsync", "launchBillingFlow",
      "consumeAsync", "enableAutoServiceReconnection", "E_USER_CANCELLED",
      "E_PENDING_PURCHASE", "offerToken"]),
    ("frontend/modules/bonus-billing/src/index.ts", ["requireNativeModule", "BonusBilling"]),
    (BONUS, ["bonus_cash_100k_v2", "bonus_cash_250k_v2", "bonus_pack_500k_v2",
             "bonus_pack_1m_v2", "modules/bonus-billing/src", "queryProducts",
             "buyProduct", "consumePurchase", "/iap/grant-bonus",
             "Play sent {products.length}/4 products", "Not Ready Yet",
             "formattedPrice", "E_USER_CANCELLED"]),
]
ANCHORS = ["const SKUS =", "/iap/grant-bonus", "Play sent {products.length}/4 products",
           "export function BonusBundles"]


def main():
    try:
        app_json = open(APP_JSON, encoding="utf-8").read()
    except OSError:
        app_json = ""
    if PACKAGE not in app_json:
        print("BONUS_NATIVE_BILLING_WRONG_PROJECT: package %s not found in %s; nothing written"
              % (PACKAGE, APP_JSON))
        return 1

    # Report live anchors (write anyway once identity passes).
    try:
        live = open(BONUS, encoding="utf-8").read()
    except OSError:
        live = ""
    for anchor in ANCHORS:
        print("ANCHOR %s: %d" % (anchor, live.count(anchor)))

    for rel in sorted(FILES):
        path = os.path.join(*rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(FILES[rel])
        print("OK: wrote %s (%d bytes)" % (rel, len(FILES[rel].encode("utf-8"))))

    problems = []
    for rel, needles in CHECKS:
        path = os.path.join(*rel.split("/"))
        try:
            content = open(path, encoding="utf-8").read()
        except OSError as e:
            problems.append("%s unreadable: %s" % (rel, e))
            continue
        for needle in needles:
            if needle not in content:
                problems.append("%s missing %r" % (rel, needle))
    bonus = open(BONUS, encoding="utf-8").read()
    if "react-native-iap" in bonus:
        problems.append("BonusBundles.tsx still mentions react-native-iap")
    for sku in ("bonus_cash_100k_v2", "bonus_cash_250k_v2",
                "bonus_pack_500k_v2", "bonus_pack_1m_v2"):
        if bonus.count(sku) != 2:
            problems.append("BonusBundles.tsx %s count %d != 2" % (sku, bonus.count(sku)))

    if problems:
        print("BONUS_NATIVE_BILLING_INCOMPLETE: " + "; ".join(problems))
        return 1
    print(MARKER)
    return 0


if __name__ == "__main__":
    sys.exit(main())
