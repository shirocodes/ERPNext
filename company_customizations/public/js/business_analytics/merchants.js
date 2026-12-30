
window.ChuiAnalyticsMerchants = (function () {
    'use strict';

    const API =
        'company_customizations.api.business_analytics.merchants.get_merchants';

    const PAGE_SIZE = 20;

    let $main = null;
    let currentPage = 1;
    let currentFilters = {};
    let latestRequest = 0;
    let merchantData = null;
    let eligibilityInfoExpanded = false;

    const EXCLUSION_DEFINITIONS = [
        {
            key: 'classification_mismatches',
            label: 'Classification mismatch',
            description:
                'A Customer was matched, but the Customer Group does not match the parcel type. For example, a B2C parcel belongs to a Customer classified as C2C, or vice versa.'
        },
        {
            key: 'ambiguous_phone',
            label: 'Ambiguous phone',
            description:
                'The sender phone number matches more than one ERPNext Customer. The system cannot identify one Customer confidently and does not attempt email fallback.'
        },
        {
            key: 'unmatched_parcels',
            label: 'Unmatched',
            description:
                'No unique Customer was identified using the sender phone, and no unique Customer was identified using the sender email fallback.'
        },
        {
            key: 'ambiguous_email',
            label: 'Ambiguous email',
            description:
                'No phone match was found, and the sender email matches more than one ERPNext Customer.'
        },
        {
            key: 'unclassified_customer',
            label: 'Unclassified Customer',
            description:
                'A Customer was matched, but their Customer Group is blank or is not B2C or C2C.'
        }
    ];

    function escapeHtml(value) {
        return String(value ?? '').replace(/[&<>"']/g, function (char) {
            return {
                '&': '&amp;',
                '<': '&lt;',
                '>': '&gt;',
                '"': '&quot;',
                "'": '&#39;'
            }[char];
        });
    }

    function formatNumber(value) {
        return Number(value || 0).toLocaleString('en-KE');
    }

    function formatPercentage(value, total) {
        if (!total) return '0.0%';

        return (
            (Number(value || 0) / Number(total) * 100).toFixed(1) + '%'
        );
    }

    function getClassification(merchant) {
        const b2c = Number(merchant.b2c_parcels || 0);
        const c2c = Number(merchant.c2c_parcels || 0);

        if (b2c > 0 && c2c > 0) return 'Mixed';
        if (b2c > 0) return 'B2C';
        if (c2c > 0) return 'C2C';

        return 'Unclassified';
    }

    function getSummaryValue(summary, keys) {
        for (const key of keys) {
            if (
                summary[key] !== undefined &&
                summary[key] !== null &&
                summary[key] !== ''
            ) {
                return summary[key];
            }
        }

        return null;
    }

    function renderLoading() {
        const $content = $main.find('#chui-analytics-content');

        $content.html(`
            <div class="chui-view-heading">
                <div>
                    <h3>Merchants</h3>
                    <p>
                        Explore merchant parcel volumes, classification
                        and merchant-level activity.
                    </p>
                </div>
            </div>

            <div class="chui-merchants-loading">
                <i class="fa fa-spinner fa-spin"></i>
                <span>Loading merchant analytics...</span>
            </div>
        `);
    }

    function renderError(message) {
        const $content = $main.find('#chui-analytics-content');

        $content.html(`
            <div class="chui-view-heading">
                <div>
                    <h3>Merchants</h3>
                    <p>Merchant analytics could not be loaded.</p>
                </div>
            </div>

            <div class="chui-merchants-error">
                <i class="fa fa-exclamation-circle"></i>
                <div>
                    <strong>Unable to load merchant data</strong>
                    <p>${escapeHtml(message || 'An unexpected error occurred.')}</p>
                    <button type="button"
                            class="btn btn-default btn-sm"
                            data-action="refresh">
                        <i class="fa fa-refresh"></i> Try Again
                    </button>
                </div>
            </div>
        `);
    }

    
    function renderSummary(summary, merchantCount) {
        const totalParcels = Number(summary.total_parcels || 0);
        const eligibleParcels = Number(summary.eligible_parcels || 0);
        const excludedParcels = Number(summary.excluded_parcels || 0);

        const b2cParcels = getSummaryValue(summary, [
            'total_b2c_parcels',
            'b2c_parcels'
        ]);

        const c2cParcels = getSummaryValue(summary, [
            'total_c2c_parcels',
            'c2c_parcels'
        ]);

        const metrics = [
            {
                label: 'Eligible Merchants',
                value: formatNumber(merchantCount),
                note: 'Unique Customers with eligible parcels.',
                title: 'Unique ERPNext Customers with at least one eligible parcel.'
            },
            {
                label: 'Total Parcels',
                value: formatNumber(totalParcels),
                note: 'All physical B2C and C2C parcels.',
                title: 'All B2C and C2C parcels before eligibility checks.'
            },
            {
                label: 'Eligible Parcels',
                value: formatNumber(eligibleParcels),
                note: 'parcels that passed matching and classification criteria.',
                title: 'Parcels matched to a unique Customer with a matching Customer Group.'
            },
            {
                label: 'B2C Parcels',
                value: b2cParcels === null
                    ? '—'
                    : formatNumber(b2cParcels),
                note: 'Includes eligible and excluded parcels.',
                title: 'All B2C parcels in the selected scope.'
            },
            {
                label: 'C2C Parcels',
                value: c2cParcels === null
                    ? '—'
                    : formatNumber(c2cParcels),
                note: 'Includes eligible and excluded parcels.',
                title: 'All C2C parcels in the selected scope.'
            },
            {
                label: 'Excluded Parcels',
                value: formatNumber(excludedParcels),
                note: 'Not included in eligible reporting.',
                title: 'Parcels that failed Customer matching or classification rules.'
            }
        ];

        return `
            <div class="chui-merchant-summary">
                ${metrics.map(metric => `
                    <div class="chui-merchant-summary-card"
                        title="${escapeHtml(metric.title)}">
                        <div class="chui-merchant-summary-top">
                            <span>${escapeHtml(metric.label)}</span>
                        </div>

                        <strong>${metric.value}</strong>

                        <small>${escapeHtml(metric.note)}</small>
                    </div>
                `).join('')}
            </div>

            <div class="chui-merchant-eligibility-guide">

                <button type="button"
                        class="chui-merchant-guide-toggle"
                        data-action="toggle-eligibility-info"
                        aria-expanded="${eligibilityInfoExpanded ? 'true' : 'false'}">

                    <span class="chui-merchant-guide-label">
                        <i class="fa fa-info-circle"></i>
                        How merchant and parcel eligibility works
                    </span>

                    <span class="chui-merchant-guide-action">
                        ${eligibilityInfoExpanded ? 'Hide explanation' : 'View explanation'}
                        <i class="fa ${eligibilityInfoExpanded ? 'fa-chevron-up' : 'fa-chevron-down'}"></i>
                    </span>
                </button>

                ${eligibilityInfoExpanded ? `
                    <div class="chui-merchant-guide-panel">

                        <div class="chui-merchant-guide-content">

                            <div class="chui-merchant-guide-item">
                                <span class="chui-merchant-guide-number">1</span>
                                <div>
                                    <strong>Customer matching</strong>
                                    <p>
                                        Sender phone is matched against Customer mobile numbers first.
                                        Email is used only when no phone match exists.
                                        Ambiguous matches are not treated as unique Customers.
                                    </p>
                                </div>
                            </div>

                            <div class="chui-merchant-guide-item">
                                <span class="chui-merchant-guide-number">2</span>
                                <div>
                                    <strong>Parcel eligibility</strong>
                                    <p>
                                        The matched Customer's Group must match the parcel type:
                                        B2C Customer to B2C parcel, or C2C Customer to C2C parcel.
                                    </p>
                                </div>
                            </div>

                            <div class="chui-merchant-guide-item">
                                <span class="chui-merchant-guide-number">3</span>
                                <div>
                                    <strong>What exclusion means</strong>
                                    <p>
                                        Parcels without a unique Customer match, with ambiguous
                                        matches, or with a mismatched or unclassified Customer Group
                                        are excluded from eligible parcel totals and merchant rankings.
                                    </p>
                                </div>
                            </div>

                        </div>

                        <button type="button"
                                class="chui-merchant-guide-close"
                                data-action="close-eligibility-info">
                            <i class="fa fa-times"></i> Close
                        </button>

                    </div>
                ` : ''}

            </div>
        `;
    }

    function renderClassificationBadge(classification) {
        const cssClass = classification.toLowerCase();

        return `
            <span class="chui-merchant-badge ${cssClass}">
                ${escapeHtml(classification)}
            </span>
        `;
    }

    function renderTable(merchants, summary, pagination) {
        const totalEligible = Number(summary.eligible_parcels || 0);
        const page = Number(pagination.page || 1);
        const pageSize = Number(pagination.page_size || PAGE_SIZE);

        if (!merchants.length) {
            return `
                <div class="chui-merchants-empty">
                    <i class="fa fa-building-o"></i>
                    <h4>No merchant records found</h4>
                    <p>
                        There are no eligible merchants for the selected
                        filters.
                    </p>
                </div>
            `;
        }

        const rows = merchants.map((merchant, index) => {
            const classification = getClassification(merchant);
            const total = Number(merchant.total_parcels || 0);
            const share = formatPercentage(total, totalEligible);
            const rank = ((page - 1) * pageSize) + index + 1;

            return `
                <tr>
                    <td class="chui-merchant-rank">${rank}</td>

                    <td>
                        <div class="chui-merchant-name">
                            <strong>
                                ${escapeHtml(
                                    merchant.merchant_name || merchant.merchant
                                )}
                            </strong>
                            <small>${escapeHtml(merchant.merchant)}</small>
                        </div>
                    </td>

                    <td>
                        ${renderClassificationBadge(classification)}
                    </td>

                    <td class="text-right chui-merchant-total">
                        <strong>${formatNumber(total)}</strong>
                    </td>

                    <td class="text-right">
                        ${formatNumber(merchant.b2c_parcels)}
                    </td>

                    <td class="text-right">
                        ${formatNumber(merchant.c2c_parcels)}
                    </td>

                    <td class="text-right">
                        <strong>${share}</strong>
                    </td>
                </tr>
            `;
        }).join('');

        return `
            <div class="chui-merchant-table-wrap">
                <table class="chui-merchant-table">
                    <thead>
                        <tr>
                            <th>#</th>
                            <th>Merchant</th>
                            <th>Classification</th>
                            <th class="text-right">Total Parcels</th>
                            <th class="text-right">B2C</th>
                            <th class="text-right">C2C</th>
                            <th class="text-right">Parcel Share</th>
                        </tr>
                    </thead>

                    <tbody>
                        ${rows}
                    </tbody>
                </table>
            </div>
        `;
    }

    function renderPagination(pagination) {
        const page = Number(pagination.page || 1);
        const totalPages = Number(pagination.total_pages || 0);
        const totalMerchants = Number(pagination.total_merchants || 0);
        const pageSize = Number(pagination.page_size || PAGE_SIZE);

        const firstRecord = totalMerchants
            ? ((page - 1) * pageSize) + 1
            : 0;

        const lastRecord = Math.min(page * pageSize, totalMerchants);

        return `
            <div class="chui-merchant-pagination">
                <div class="chui-merchant-pagination-info">
                    Showing
                    <strong>
                        ${formatNumber(firstRecord)}–${formatNumber(lastRecord)}
                    </strong>
                    of
                    <strong>${formatNumber(totalMerchants)}</strong>
                    merchants
                </div>

                <div class="chui-merchant-pagination-controls">
                    <button type="button"
                            class="btn btn-default btn-sm"
                            data-page="${page - 1}"
                            ${!pagination.has_previous_page ? 'disabled' : ''}>
                        <i class="fa fa-chevron-left"></i> Previous
                    </button>

                    <span>
                        Page <strong>${formatNumber(page)}</strong>
                        of <strong>${formatNumber(totalPages)}</strong>
                    </span>

                    <button type="button"
                            class="btn btn-default btn-sm"
                            data-page="${page + 1}"
                            ${!pagination.has_next_page ? 'disabled' : ''}>
                        Next <i class="fa fa-chevron-right"></i>
                    </button>
                </div>
            </div>
        `;
    }

    function render() {
        if (!merchantData) {
            renderLoading();
            return;
        }

        const $content = $main.find('#chui-analytics-content');

        const summary = merchantData.summary || {};
        const merchants = merchantData.merchants || [];
        const pagination = merchantData.pagination || {};

        $content.html(`
            <div class="chui-view-heading">
                <div>
                    <h3>Merchants</h3>
                    <p>
                        Explore merchant parcel volumes, B2C and C2C
                        distribution, rankings and merchant-level activity.
                    </p>
                </div>

                ${/*<button type="button"
                        class="btn btn-default btn-sm"
                        data-action="refresh">
                    <i class="fa fa-refresh"></i> Refresh
                </button> */""}
            </div>

            ${renderSummary(summary, merchantData.merchant_count || 0)}

            <div class="chui-merchant-section-heading">
                <div>
                    <h4>Merchant Performance</h4>
                    <p>
                        Ranked by eligible parcel volume, highest first.
                        Only merchants with eligible parcels are included.
                    </p>
                </div>

                <span class="chui-merchant-page-size">
                    ${formatNumber(pagination.page_size || PAGE_SIZE)} per page
                </span>
            </div>

            ${renderTable(merchants, summary, pagination)}

            ${renderPagination(pagination)}

            <div class="chui-merchant-generated">
                <span>
                    <i class="fa fa-clock-o"></i>
                    Generated:
                    ${escapeHtml(merchantData.generated_at || 'Not available')}
                </span>

                <span>
                    Merchant rankings include eligible parcels only.
                </span>
            </div>
        `);
    }

    function load(showLoading) {
        const requestId = ++latestRequest;

        if (showLoading || !merchantData) {
            renderLoading();
        }

        frappe.call({
            method: API,
            args: {
                filters: currentFilters,
                page: currentPage,
                page_size: PAGE_SIZE
            },
            freeze: false,

            callback: function (response) {
                if (requestId !== latestRequest) return;

                const result = response.message;

                if (!result || !result.success) {
                    renderError(
                        'The server returned an invalid analytics response.'
                    );
                    return;
                }

                merchantData = result;
                currentPage = Number(result.pagination.page || 1);

                render();
            },

            error: function (error) {
                if (requestId !== latestRequest) return;

                console.error('Merchant analytics error:', error);

                renderError(
                    error && error.message
                        ? error.message
                        : 'Please check your connection and try again.'
                );
            }
        });
    }

    
    function bindEvents() {
        const $content = $main.find('#chui-analytics-content');

        // Remove only this module's previous handlers.
        $content.off('.chuiMerchants');

        // Direct click binding for eligibility information.
        $content.on('click.chuiMerchants', function (event) {
            const toggle = event.target.closest(
                '[data-action="toggle-eligibility-info"]'
            );

            const close = event.target.closest(
                '[data-action="close-eligibility-info"]'
            );

            if (!toggle && !close) return;

            event.preventDefault();
            event.stopPropagation();

            if (close) {
                eligibilityInfoExpanded = false;
            } else {
                eligibilityInfoExpanded = !eligibilityInfoExpanded;
            }

            render();
        });

        // Refresh.
        $content.on(
            'click.chuiMerchants',
            '[data-action="refresh"]',
            function (event) {
                event.preventDefault();
                event.stopPropagation();
                event.stopImmediatePropagation();
                load(true);
            }
        );

        // Pagination.
        $content.on(
            'click.chuiMerchants',
            '[data-page]',
            function (event) {
                event.preventDefault();
                event.stopPropagation();
                event.stopImmediatePropagation();

                const nextPage = Number($(this).attr('data-page'));

                if (!nextPage || nextPage === currentPage) return;
                if ($(this).prop('disabled')) return;

                currentPage = nextPage;
                load(true);
            }
        );
    }


    function init(main) {
        $main = main;
        bindEvents();
    }

    function setFilters(filters) {
        currentFilters = filters || {};
        currentPage = 1;
        eligibilityInfoExpanded = false;

        load(true);
    }

    return {
        init: init,

        render: function () {
            load(true);
        },

        refresh: function () {
            load(true);
        },

        setFilters: setFilters
    };
})();
