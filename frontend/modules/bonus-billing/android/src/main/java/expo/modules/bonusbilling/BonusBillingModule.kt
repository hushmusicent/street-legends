package expo.modules.bonusbilling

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
