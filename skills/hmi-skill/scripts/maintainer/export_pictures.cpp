// Maintenance only: export the real installed Common Pic registry and previews.
// The resulting skill is consumed without this executable or a DLL dependency.
#include "common/CommonPictureCatalog.h"
#include "tn_static_button_draw.h"
#include <QGuiApplication>
#include <QCryptographicHash>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMap>
#include <QHash>
#include <QBuffer>
#include <QPainter>
#include <QTextStream>

static QString keyHash(const QString &key)
{
    return QString::fromLatin1(QCryptographicHash::hash(key.toUtf8(), QCryptographicHash::Sha256).toHex().left(20));
}

static bool saveJson(const QString &fileName, const QJsonObject &value)
{
    QFile file(fileName);
    if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate)) return false;
    auto bytes = QJsonDocument(value).toJson(QJsonDocument::Indented);
    return file.write(bytes) == bytes.size();
}

int main(int argc, char **argv)
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    QGuiApplication app(argc, argv);
    if (argc != 2) return 2;
    QDir output(QString::fromLocal8Bit(argv[1]));
    if (output.exists() || !output.mkpath("groups") || !output.mkpath("previews")) return 3;
    QMap<QString, QJsonArray> groups;
    QMap<QString, QString> categories;
    int tested = 0, failed = 0, processed = 0, deduplicated = 0;
    QHash<QByteArray, QString> previewFilesByHash;
    auto entries = CommonPictureCatalog::allPictures();
    for (const auto &entry : entries) {
        auto preset = CommonPictureCatalog::buildPresetProps(entry);
        auto info = queryPicInfo(entry.pictureKey);
        if (info.isEmpty()) return 4;
        QJsonObject item = QJsonObject::fromVariantMap(CommonPictureCatalog::describePicture(entry));
        item.insert("preset", QJsonObject::fromVariantMap(preset));
        item.insert("identity", QJsonObject::fromVariantMap(info));
        item.insert("isMultiState", info.value("isMultiState").toBool());
        item.insert("formalStateBindingAllowed", CommonPictureCatalog::isFormalStateBindingAllowed(entry));
        item.insert("decorativePipe", CommonPictureCatalog::isDecorativePipePicture(entry));
        QMap<QString, CommonPictureCatalog::ParamDefinition> definitions;
        for (const auto &path : {entry.groupKey, entry.pictureKey})
            for (const auto &param : CommonPictureCatalog::paramDefinitionsForGroup(path))
                definitions.insert(param.name, param);
        QJsonArray parameters;
        for (const auto &param : definitions) {
            parameters.append(QJsonObject{{"name", param.name}, {"type", param.type},
                {"registeredDefault", param.defaultValue}, {"options", QJsonArray::fromStringList(param.options)}});
        }
        item.insert("parameters", parameters);
        QJsonArray previews;
        const auto states = preset.value("imageStates").toList();
        // Render every registered state, not just a label or empty canvas.
        const int stateCount = qMax(1, states.size());
        for (int i = 0; i < stateCount; ++i) {
            QVariantMap renderProps = preset;
            QString stateValue;
            if (!states.isEmpty()) {
                auto state = states.at(i).toMap();
                stateValue = state.value("value").toString();
                renderProps.insert("imageStates", QVariantList{state});
                // Container value is liquid level; do not substitute state index.
                if (!preset.contains("liquidColor")) renderProps.insert("value", stateValue);
            }
            QPixmap canvas(160, 120);
            canvas.fill(Qt::transparent);
            bool painted;
            {
                QPainter painter(&canvas);
                painter.setRenderHint(QPainter::Antialiasing, true);
                painted = CommonPictureCatalog::paint(&painter, QRectF(4, 4, 152, 112), renderProps);
            }
            int pixels = CommonPictureCatalog::visiblePixelCount(canvas);
            QByteArray encoded;
            QBuffer buffer(&encoded);
            if (!buffer.open(QIODevice::WriteOnly) || !canvas.save(&buffer, "PNG")) return 5;
            const QByteArray contentHash = QCryptographicHash::hash(encoded, QCryptographicHash::Sha256);
            QString name = previewFilesByHash.value(contentHash);
            if (name.isEmpty()) {
                name = "previews/" + keyHash(entry.pictureKey) + "-" + QString::number(i) + ".png";
                QFile file(output.filePath(name));
                if (!file.open(QIODevice::WriteOnly | QIODevice::Truncate)
                    || file.write(encoded) != encoded.size()) return 5;
                previewFilesByHash.insert(contentHash, name);
            } else {
                ++deduplicated;
            }
            bool visible = painted && pixels > 0;
            ++tested;
            if (!visible) ++failed;
            previews.append(QJsonObject{{"stateValue", stateValue}, {"file", name},
                {"contentSha256", QString::fromLatin1(contentHash.toHex())},
                {"paintReturned", painted}, {"visiblePixels", pixels}, {"visible", visible}});
        }
        item.insert("previews", previews);
        groups[entry.groupKey].append(item);
        categories[entry.groupKey] = entry.categoryKey;
        if (++processed % 500 == 0) QTextStream(stdout) << "pictures " << processed << "/" << entries.size() << Qt::endl;
    }
    QJsonArray index;
    for (auto it = groups.cbegin(); it != groups.cend(); ++it) {
        auto filename = "groups/" + keyHash(it.key()) + ".json";
        if (!saveJson(output.filePath(filename), QJsonObject{{"group", it.key()},
                {"category", categories[it.key()]}, {"pictures", it.value()}})) return 6;
        index.append(QJsonObject{{"group", it.key()}, {"category", categories[it.key()]},
                                {"file", filename}, {"pictureCount", it.value().size()}});
    }
    QJsonObject root{{"schemaVersion", 1}, {"catalogVersion", CommonPictureCatalog::catalogVersion()},
        {"pictureCount", entries.size()}, {"groups", index}, {"previewCount", tested},
        {"uniquePreviewCount", previewFilesByHash.size()}, {"deduplicatedPreviewCount", deduplicated},
        {"failedPreviews", failed}, {"previewScope", "Real registered state renders at 160x120; nonempty pixels do not prove semantic state meaning or all option combinations."}};
    if (!saveJson(output.filePath("index.json"), root)) return 7;
    QTextStream(stdout) << "completed " << entries.size() << " pictures; " << tested << " previews; "
                        << previewFilesByHash.size() << " unique PNGs; " << deduplicated
                        << " deduplicated; " << failed << " nonvisible" << Qt::endl;
    return 0;
}
