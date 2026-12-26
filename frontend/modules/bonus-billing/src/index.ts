import { requireNativeModule } from 'expo-modules-core';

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
